namespace MC3.Web

open System
open System.Text.Json.Nodes
open MC3.Engine
open MC3.Engine.Decisions

/// <summary>
/// A posted HTML form: field name -&gt; every posted value (a multi-select
/// posts several values under one name). Abstracted from HTTP so the
/// form-reading logic is testable without a server — the Python tests use
/// Werkzeug's MultiDict (what Flask's request.form is) the same way.
/// </summary>
type FormData = Map<string, string list>

/// <summary>Construct and read a <see cref="FormData"/>.</summary>
module FormData =

    let empty : FormData = Map.empty

    let ofList (pairs: (string * string list) list) : FormData =
        pairs |> Map.ofList

    /// Convenience: a form from single-value fields.
    let ofSingles (pairs: (string * string) list) : FormData =
        pairs |> List.map (fun (k, v) -> k, [ v ]) |> Map.ofList

    /// The first value of a field ("" when absent).
    let get (name: string) (form: FormData) : string =
        match Map.tryFind name form with
        | Some (v :: _) -> v
        | _ -> ""

    /// The first value of a field, when present.
    let tryGet (name: string) (form: FormData) : string option =
        match Map.tryFind name form with
        | Some (v :: _) -> Some v
        | _ -> None

    /// Every value of a field ([] when absent).
    let getAll (name: string) (form: FormData) : string list =
        Map.tryFind name form |> Option.defaultValue []

/// <summary>
/// Reading the player's answers out of the posted HTML form. Port of
/// webapp/forms.py.
///
/// The form field names come from the decision's choice specs, so every step
/// is read the same way and the routes never look at individual fields
/// (Decision 1, whose fields are the attributes themselves, is the one
/// declared exception).
/// </summary>
module Forms =

    /// The decision context the specs are read with. The caller builds it from
    /// the lifepath state (the specs may depend on the pending result).
    let private specsOf (decision: Decision) (ctx: DecisionContext) : ChoiceSpec list =
        decision.choices |> Option.map (fun f -> f ctx) |> Option.defaultValue []

    /// The current step's choice specs, read from the posted form. Multi-select
    /// specs always answer (an empty list when nothing was posted); scalar specs
    /// answer only when the field was posted. A number spec answers an int when
    /// it parses, and the raw text otherwise (the decision's own validation
    /// reports it with the field's label).
    let choicesFor (decision: Decision) (ctx: DecisionContext)
            (form: FormData) : Map<string, JsonNode> =
        specsOf decision ctx
        |> List.choose (fun spec ->
            match spec.kind with
            | ChoiceKind.Note ->
                // Informational only: no form field, so no answer to read,
                // even from a hand-crafted post.
                None
            | ChoiceKind.Multi ->
                let arr = JsonArray()
                FormData.getAll spec.name form
                |> List.iter (fun v -> arr.Add(JsonValue.Create(v) :> JsonNode))
                Some (spec.name, arr :> JsonNode)
            | ChoiceKind.Number ->
                match FormData.tryGet spec.name form with
                | None -> None
                | Some "" -> Some (spec.name, JsonValue.Create("") :> JsonNode)
                | Some v ->
                    match Int32.TryParse(v) with
                    | true, i -> Some (spec.name, JsonValue.Create(i) :> JsonNode)
                    | false, _ -> Some (spec.name, JsonValue.Create(v) :> JsonNode)
            | ChoiceKind.Select
            | ChoiceKind.Text ->
                match FormData.tryGet spec.name form with
                | None -> None
                | Some v -> Some (spec.name, JsonValue.Create(v) :> JsonNode))
        |> Map.ofList

    /// Decision 1: the starting attributes, straight from the form. A missing
    /// or unparsable attribute is a rule error naming the attribute.
    let attributeValues (character: Character) (form: FormData) : Map<string, int> =
        character.attributes
        |> Map.map (fun name _ ->
            match FormData.tryGet name form with
            | Some v ->
                match Int32.TryParse(v) with
                | true, i -> i
                | false, _ -> decisionError $"{name} must be a number."
            | None -> decisionError $"{name} must be a number.")

    /// The answers to a step: (choices, attribute values or None). Decision 1
    /// also returns the attribute values; every other step returns None.
    let readAnswers (decision: Decision) (ctx: DecisionContext) (form: FormData)
            : Map<string, JsonNode> * Map<string, int> option =
        let choices = choicesFor decision ctx form
        let values =
            if decision.answersAttributes then Some (attributeValues ctx.character form)
            else None
        choices, values
