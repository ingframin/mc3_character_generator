namespace MC3.Engine.Decisions

open MC3.Engine

/// <summary>
/// The kind of a choice spec: what form field the UI renders.
/// </summary>
[<RequireQualifiedAccess>]
type ChoiceKind =
    | Select
    | Multi
    | Number
    | Text
    /// Informational only: rendered as a message with no form field.
    /// Never read as an answer, even from a hand-crafted post.
    | Note

/// <summary>
/// A player's answer to a choice spec, read out of the posted form. Single-value
/// specs (select/text) carry Text, number specs carry Number, and multi-select
/// specs carry Multi. (The Python original stores a plain str / int / list.)
/// </summary>
[<RequireQualifiedAccess>]
type ChoiceAnswer =
    | Text of string
    | Number of int
    | Multi of string list

/// <summary>
/// A choice spec: what a decision asks the player. The UI renders it as a form
/// field; the helpers in the Choices module validate the answers against it.
///
/// Optional keys of the Python dict become option / list fields here; specs are
/// built with record expressions, usually from a 'defaultSpec' base.
/// </summary>
type ChoiceSpec = {
    name: string
    label: string
    kind: ChoiceKind
    count: int option
    options: string list
    minValue: int option
    maxValue: int option
    /// Another spec that must not receive the same answer (Decision 8).
    distinctFrom: string option
    /// The point pool this spec draws on (Decision 8).
    budget: string option
}

/// The player's form answers to a step, by spec name.
type ChoiceMap = Map<string, ChoiceAnswer>

/// <summary>
/// Choice specs: what a decision asks the player, and how answers are read.
///
/// The validation here is deliberately separate from the decisions: it only
/// knows about specs and answers, so every step validates its choices the same
/// way.
/// </summary>
module Choices =

    /// A minimal spec base; decisions override the fields they need.
    let defaultSpec : ChoiceSpec = {
        name = ""
        label = ""
        kind = ChoiceKind.Select
        count = None
        options = []
        minValue = None
        maxValue = None
        distinctFrom = None
        budget = None
    }

    /// Render an answer the way the Python f-strings did, for error messages.
    let private showAnswer (answer: ChoiceAnswer) : string =
        match answer with
        | ChoiceAnswer.Text s -> s
        | ChoiceAnswer.Number n -> string n
        | ChoiceAnswer.Multi vals ->
            vals |> List.map (fun v -> $"'{v}'") |> String.concat ", " |> fun inner -> $"[{inner}]"

    /// The single answer to a select/number/text spec.
    let choiceValue (choices: ChoiceMap) (name: string) (spec: ChoiceSpec option) : ChoiceAnswer =
        let answer =
            match Map.tryFind name choices with
            | None -> decisionError $"Missing choice: {name}"
            | Some (ChoiceAnswer.Text "") -> decisionError $"Missing choice: {name}"
            | Some a -> a
        match spec with
        | Some s when not (List.isEmpty s.options) ->
            let valid =
                match answer with
                | ChoiceAnswer.Text v -> List.contains v s.options
                // an int or a list is never among the string options (Python:
                // 3 not in ["a", "b"]), so such an answer is refused
                | ChoiceAnswer.Number _
                | ChoiceAnswer.Multi _ -> false
            if not valid then
                decisionError $"Invalid choice for {name}: {showAnswer answer}"
            answer
        | _ -> answer

    /// The answers to a multi-select spec (duplicates rejected). A single
    /// string answer is coerced to a one-element list. When exact is true and
    /// the spec declares a count, exactly that many answers are required.
    let multiValues (choices: ChoiceMap) (spec: ChoiceSpec) (exact: bool) : string list =
        let name = spec.name
        let values =
            match Map.tryFind name choices with
            | None -> []
            | Some (ChoiceAnswer.Multi vals) -> vals
            | Some (ChoiceAnswer.Text s) -> [ s ]
            | Some (ChoiceAnswer.Number n) -> [ string n ]
        if exact && spec.count.IsSome && List.length values <> spec.count.Value then
            decisionError $"Choose exactly {spec.count.Value} for {spec.label}"
        if values |> Set.ofList |> Set.count <> List.length values then
            decisionError $"Duplicate choice for {name}"
        values
        |> List.iter (fun value ->
            if not (List.contains value spec.options) then
                decisionError $"Invalid choice for {name}: {value}")
        values

    /// Every talent the character may take through the given skills: the union
    /// of each skill's eligible talents, in order, without duplicates.
    let talentsFor (c: Character) (skills: string list) : string list =
        ([], skills)
        ||> List.fold (fun acc skill ->
            (acc, Talents.eligible c skill)
            ||> List.fold (fun acc' name ->
                if List.contains name acc' then acc' else acc' @ [ name ]))

    // ------------------------------------------------------------------
    // Constraints a choice spec may carry, for the user interface
    // ------------------------------------------------------------------

    /// Spec pairs that must not receive the same answer.
    ///
    /// A spec declares it with "distinct_from": "&lt;other spec name&gt;" (Decision 8:
    /// the two attributes, and the two skills, must differ). A declaration
    /// naming a spec that is not present is ignored.
    let exclusivePairs (specs: ChoiceSpec list) : (string * string) list =
        let names = specs |> List.map (fun s -> s.name) |> Set.ofList
        specs
        |> List.choose (fun s ->
            match s.distinctFrom with
            | Some other when Set.contains other names -> Some (s.name, other)
            | _ -> None)

    /// Specs that share one pool of points, by group name, in spec order.
    ///
    /// A spec joins a group with "budget": "&lt;group name&gt;" (Decision 8: the Life
    /// point conversions and the Promotion spends all draw on the same total).
    let budgetGroups (specs: ChoiceSpec list) : Map<string, ChoiceSpec list> =
        specs
        |> List.choose (fun s ->
            match s.budget with
            | Some group when not (System.String.IsNullOrEmpty group) -> Some (group, s)
            | _ -> None)
        |> List.groupBy fst
        |> List.map (fun (group, items) -> group, items |> List.map snd)
        |> Map.ofList
