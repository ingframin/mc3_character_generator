namespace MC3.Engine.Decisions

open System
open System.Text.Json.Nodes
open MC3.Engine

/// <summary>
/// Decision 4: Environment, core table (d4_environment.py), and the shared
/// logic its faction variants build on.
///
/// Roll 1d6 on the Environment Table. One Life point chooses the result. Gain
/// +1 to one of the two listed attributes, one rank in the listed skill, and a
/// piece of regional equipment.
///
/// The Python faction variants subclass this decision. Here they are separate
/// Decision values that reuse the helpers in this module: the recorded-input
/// readers, the result builders and the table accessors. Note the environment
/// table's keys are "attribute bonus" (lowercase) and "skill" (a single
/// string), unlike the social status table's "Attribute Bonus" and "skills".
/// </summary>
module D4Environment =

    let title = "Decision 4: Environment"

    let private corePrompt =
        "Roll 1d6 on the Environment Table. One Life point chooses the " +
        "result. Gain +1 to one of the two listed attributes, one rank in " +
        "the listed skill, and a piece of regional equipment."

    // ------------------------------------------------------------------
    // JSON shape helpers (shared by the Decision 4 variants)
    // ------------------------------------------------------------------

    let toObjList (arr: JsonArray) : JsonObject list =
        arr
        |> Seq.choose (fun item ->
            match item with :? JsonObject as o -> Some o | _ -> None)
        |> Seq.toList

    let asObj (node: JsonNode) : JsonObject =
        match node with
        | :? JsonObject as o -> o
        | _ -> decisionError "Expected a JSON object"

    let cloneObj (obj: JsonObject) : JsonObject =
        obj.DeepClone() :?> JsonObject

    let getBool (key: string) (row: JsonObject) : bool =
        match row.[key] with
        | :? JsonValue as v ->
            match v.TryGetValue<bool>() with
            | true, b -> b
            | false, _ -> false
        | _ -> false

    let getIntOpt (key: string) (row: JsonObject) : int option =
        match row.[key] with
        | :? JsonValue as v ->
            match v.TryGetValue<int>() with
            | true, i -> Some i
            | false, _ -> None
        | _ -> None

    let getStringOpt (key: string) (row: JsonObject) : string option =
        match row.[key] with
        | :? JsonValue as v ->
            match v.TryGetValue<string>() with
            | true, s -> Some s
            | false, _ -> None
        | _ -> None

    // ------------------------------------------------------------------
    // Reading the recorded input (shared by the Decision 4 variants)
    // ------------------------------------------------------------------

    let answerOfNode (node: JsonNode) : ChoiceAnswer =
        match node with
        | null -> ChoiceAnswer.Text ""
        | :? JsonArray as arr ->
            arr
            |> Seq.choose (fun item ->
                match item with
                | :? JsonValue as v ->
                    match v.TryGetValue<string>() with
                    | true, s -> Some s
                    | false, _ -> None
                | _ -> None)
            |> Seq.toList
            |> ChoiceAnswer.Multi
        | :? JsonValue as v ->
            match v.TryGetValue<string>() with
            | true, s -> ChoiceAnswer.Text s
            | false, _ ->
                match v.TryGetValue<int>() with
                | true, i -> ChoiceAnswer.Number i
                | false, _ -> ChoiceAnswer.Text (v.ToString())
        | _ -> ChoiceAnswer.Text (node.ToString())

    let toChoiceMap (choices: Map<string, JsonNode>) : ChoiceMap =
        choices |> Map.map (fun _ node -> answerOfNode node)

    let readChoice (map: ChoiceMap) (name: string) (spec: ChoiceSpec option) : string =
        match Choices.choiceValue map name spec with
        | ChoiceAnswer.Text s -> s
        | ChoiceAnswer.Number n -> string n
        | ChoiceAnswer.Multi _ -> decisionError $"Invalid choice for {name}"

    /// Render a JSON value the way the Python f-strings did in the log lines:
    /// null becomes "None", booleans "True"/"False", lists "[1, 2]".
    let renderNode (node: JsonNode) : string =
        let renderValue (v: JsonValue) : string =
            match v.TryGetValue<string>() with
            | true, s -> s
            | false, _ ->
                match v.TryGetValue<int>() with
                | true, i -> string i
                | false, _ ->
                    match v.TryGetValue<bool>() with
                    | true, b -> if b then "True" else "False"
                    | false, _ -> v.ToString()
        match node with
        | null -> "None"
        | :? JsonValue as v -> renderValue v
        | :? JsonArray as arr ->
            arr
            |> Seq.map (fun item ->
                match item with
                | :? JsonValue as v -> renderValue v
                | null -> "None"
                | other -> other.ToString())
            |> String.concat ", "
            |> fun inner -> $"[{inner}]"
        | _ -> node.ToString()

    /// Split on the first '|', like Python's str.partition.
    let partition (separator: char) (text: string) : string * string =
        let index = text.IndexOf(separator)
        if index < 0 then text, ""
        else text.Substring(0, index), text.Substring(index + 1)

    // ------------------------------------------------------------------
    // Table access and result building (core)
    // ------------------------------------------------------------------

    let environmentRows () : JsonObject list =
        Tables.environment() |> toObjList

    let makeRollResult (rng: Random) : JsonObject =
        let roll = Dice.d6 rng
        let row = Tables.environmentFor roll
        let obj = JsonObject()
        obj.["roll"] <- JsonBuild.intNode roll
        obj.["environment"] <- JsonBuild.strNode (Tables.getString "Environment" row)
        obj.["data"] <- row.DeepClone()
        obj

    let makePickResult (optionId: string) : JsonObject =
        match environmentRows () |> List.tryFind (fun row -> Tables.getString "Environment" row = optionId) with
        | None -> decisionError $"Unknown environment: {optionId}"
        | Some row ->
            let obj = JsonObject()
            obj.["roll"] <- null
            obj.["environment"] <- JsonBuild.strNode (Tables.getString "Environment" row)
            obj.["data"] <- row.DeepClone()
            obj.["picked"] <- JsonBuild.boolNode true
            obj

    let optionsFor () : OptionItem list =
        environmentRows ()
        |> List.map (fun row ->
            let name = Tables.getString "Environment" row
            { id = name
              label = name
              lp = 1
              action = "pick"
              note = None })

    /// The core choice spec: the +1 attribute bonus of the result's row.
    let specsFor (result: JsonObject option) : ChoiceSpec list =
        match result with
        | None -> []
        | Some r ->
            let row = asObj r.["data"]
            [ { Choices.defaultSpec with
                  name = "attribute"
                  label = "Attribute bonus (+1): choose one"
                  kind = ChoiceKind.Select
                  count = Some 1
                  options = Tables.getStringList "attribute bonus" row } ]

    // ------------------------------------------------------------------
    // Applying (core)
    // ------------------------------------------------------------------

    let private applyD4 (c: Character) (input: DecisionInput) : Character =
        let c = Character.spendLp input.lpSpent title c
        let result =
            input.result
            |> Option.defaultWith (fun () -> decisionError "Roll or pick a result first.")
        let choiceMap = toChoiceMap input.choices
        let row = asObj result.["data"]
        let environmentName = Tables.getString "Environment" row
        let specs = specsFor (Some result) |> List.map (fun s -> s.name, s) |> Map.ofList

        let attribute = readChoice choiceMap "attribute" (Map.tryFind "attribute" specs)
        let c = Character.raiseAttribute attribute 1 c
        let _, c = Character.trainSkill (Tables.getString "skill" row) 1 "E" c
        let c = { c with environment = Some environmentName }

        // The region the character grew up in, read in the heritage's (or the
        // faction's) column of the region table.
        let column =
            match c.heritage with
            | Some h when not (String.IsNullOrEmpty h) -> Some h
            | _ -> c.faction
        let regionRow =
            Tables.region()
            |> toObjList
            |> List.tryFind (fun r -> Tables.getString "Environment" r = environmentName)
        let c =
            match regionRow, column with
            | Some rr, Some col ->
                match rr.[col] with
                | null -> c
                | node -> Character.log $"Grew up in {renderNode node} ({environmentName})" c
            | _ -> c
        let equip =
            Tables.regionalEquipment()
            |> toObjList
            |> List.tryFind (fun e -> Tables.getString "Environment" e = environmentName)
        match equip with
        | Some e -> Character.addEquipment (Tables.getString "Equipment" e) c
        | None -> c

    // ------------------------------------------------------------------
    // The core decision
    // ------------------------------------------------------------------

    let decision : Decision =
        { Decision.baseDecision "d4" title corePrompt with
            canRoll = true
            options = Some (fun _ -> optionsFor ())
            roll = Some (fun ctx -> makeRollResult ctx.rng)
            pick = Some (fun _ optionId -> makePickResult optionId)
            choices = Some (fun ctx -> specsFor ctx.state.result)
            apply = applyD4 }
