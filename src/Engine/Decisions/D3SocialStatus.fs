namespace MC3.Engine.Decisions

open System
open System.Text.Json.Nodes
open MC3.Engine

/// <summary>
/// Decision 3: Social status, core table (d3_social_status.py), and the
/// shared logic its faction variants build on.
///
/// Roll 2d6 on the Social Status Table. One Life point selects any result up
/// to Upper Status; two Life points select Elite Status.
///
/// The Python faction variants subclass this decision and override
/// roll/pick/options/choices/apply. Here they are separate Decision values
/// that reuse the helpers in this module: the table accessors (parameterised
/// by the faction, whose source book replaces the core table), the
/// recorded-input readers, and <see cref="applyStatusRow"/>, the mechanical
/// core of apply (attribute bonuses, skill ranks, earnings floor, status,
/// apparel and lodgings). Each variant's apply decides which row and which
/// item spec to feed it — the Python original reads self.result, which some
/// variants update before calling super().apply and some do not.
/// </summary>
module D3SocialStatus =

    /// Every Decision 3 variant shares this title (the Python subclasses only
    /// override the prompt).
    let title = "Decision 3: Social Status"

    let private corePrompt =
        "Roll 2d6 on the Social Status Table. One Life point selects any " +
        "result up to Upper Status; two Life points select Elite Status."

    // ------------------------------------------------------------------
    // JSON shape helpers
    // ------------------------------------------------------------------

    /// The JsonObject rows of a table array.
    let toObjList (arr: JsonArray) : JsonObject list =
        arr
        |> Seq.choose (fun item ->
            match item with :? JsonObject as o -> Some o | _ -> None)
        |> Seq.toList

    /// A JsonNode that must be a JsonObject (a result's "data" row).
    let asObj (node: JsonNode) : JsonObject =
        match node with
        | :? JsonObject as o -> o
        | _ -> decisionError "Expected a JSON object"

    /// A deep copy of a JsonObject (DeepClone returns JsonNode).
    let cloneObj (obj: JsonObject) : JsonObject =
        obj.DeepClone() :?> JsonObject

    /// A boolean table field (Python row.get(key): absent reads as false).
    let getBool (key: string) (row: JsonObject) : bool =
        match row.[key] with
        | :? JsonValue as v ->
            match v.TryGetValue<bool>() with
            | true, b -> b
            | false, _ -> false
        | _ -> false

    /// An optional integer table field (Python row.get(key)): None when absent.
    let getIntOpt (key: string) (row: JsonObject) : int option =
        match row.[key] with
        | :? JsonValue as v ->
            match v.TryGetValue<int>() with
            | true, i -> Some i
            | false, _ -> None
        | _ -> None

    /// An optional string table field (Python row.get(key)): None when absent.
    let getStringOpt (key: string) (row: JsonObject) : string option =
        match row.[key] with
        | :? JsonValue as v ->
            match v.TryGetValue<string>() with
            | true, s -> Some s
            | false, _ -> None
        | _ -> None

    // ------------------------------------------------------------------
    // Reading the recorded input (shared by the Decision 3 variants)
    // ------------------------------------------------------------------

    /// A JSON choice answer as a ChoiceAnswer: a string is Text, a number is
    /// Number, an array of strings is Multi (the Python dict held plain values).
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

    /// The single string answer to a select spec, validated against its options.
    let readChoice (map: ChoiceMap) (name: string) (spec: ChoiceSpec option) : string =
        match Choices.choiceValue map name spec with
        | ChoiceAnswer.Text s -> s
        | ChoiceAnswer.Number n -> string n
        | ChoiceAnswer.Multi _ -> decisionError $"Invalid choice for {name}"

    /// The answers to a multi-select spec (exactly spec.count, no duplicates).
    let readMulti (map: ChoiceMap) (spec: ChoiceSpec) : string list =
        Choices.multiValues map spec true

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

    /// Format an int the way Python's f"{n:+d}" did: always signed.
    let signed (i: int) : string =
        if i >= 0 then $"+{i}" else string i

    // ------------------------------------------------------------------
    // Table access, parameterised by the faction (None = the core table)
    // ------------------------------------------------------------------

    /// The social status rows of a faction (the core table if it has none).
    let rows (faction: string option) : JsonObject list =
        Tables.statusTable faction |> toObjList

    /// The equipment/items-of-interest rows of a faction's statuses.
    let equipRows (faction: string option) : JsonObject list =
        Tables.statusEquipmentTable faction |> toObjList

    /// Every status row covering a roll (a roll can cover several rows:
    /// the Mishima 6-8 offers a choice between two castes).
    let rowsForRoll (faction: string option) (roll: int) : JsonObject list =
        rows faction |> List.filter (fun row -> Tables.coversRoll row roll)

    /// The first status row covering a roll. Raises on a miss.
    let rowForRoll (faction: string option) (roll: int) : JsonObject =
        Tables.lookup (Tables.statusTable faction) roll "social status row"

    /// The equipment row of a status. Raises on a miss.
    let equipmentRow (faction: string option) (status: string) : JsonObject =
        equipRows faction
        |> List.tryFind (fun row -> Tables.getString "status" row = status)
        |> Option.defaultWith (fun () -> decisionError $"No items of interest for status: {status}")

    // ------------------------------------------------------------------
    // Result building (core roll and pick)
    // ------------------------------------------------------------------

    /// The result of rolling 2d6 on the faction's status table.
    let makeRollResult (faction: string option) (rng: Random) : JsonObject =
        let roll = Dice.d6x2 rng
        let row = rowForRoll faction roll
        let obj = JsonObject()
        obj.["roll"] <- JsonBuild.intNode roll
        obj.["status"] <- JsonBuild.strNode (Tables.getString "status" row)
        obj.["data"] <- row.DeepClone()
        obj

    /// The result of buying a status with Life points (roll = null).
    let makePickResult (faction: string option) (optionId: string) : JsonObject =
        match rows faction |> List.tryFind (fun row -> Tables.getString "status" row = optionId) with
        | None -> decisionError $"Unknown social status: {optionId}"
        | Some row ->
            let obj = JsonObject()
            obj.["roll"] <- null
            obj.["status"] <- JsonBuild.strNode (Tables.getString "status" row)
            obj.["data"] <- row.DeepClone()
            obj.["picked"] <- JsonBuild.boolNode true
            obj

    /// The core pick options: one per status row, two Life points for Elite.
    let optionsFor (faction: string option) : OptionItem list =
        rows faction
        |> List.map (fun row ->
            let status = Tables.getString "status" row
            let earnings = Tables.getInt "earnings" row
            { id = status
              label = $"{status} (Earnings {earnings})"
              lp = if status = "Elite" then 2 else 1
              action = "pick"
              note = None })

    // ------------------------------------------------------------------
    // Choice specs and the mechanical core of apply
    // ------------------------------------------------------------------

    /// The "pick one item of interest" spec of a status.
    let itemSpec (faction: string option) (status: string) : ChoiceSpec =
        let equip = equipmentRow faction status
        { Choices.defaultSpec with
            name = "item"
            label = "Pick one item of interest"
            kind = ChoiceKind.Select
            count = Some 1
            options = Tables.getStringList "Items of Interest" equip }

    /// The core choice specs: just the item of interest of the result's status.
    let specsFor (faction: string option) (result: JsonObject option) : ChoiceSpec list =
        match result with
        | None -> []
        | Some r -> [ itemSpec faction (Tables.getString "status" r) ]

    /// The mechanical core of Decision 3 apply: spend the Life points, apply
    /// the status row's attribute bonuses and skill ranks, set the earnings
    /// floor and the status (a direct assignment, as in the Python original —
    /// no "status changed" line), and add the chosen item, the apparel and the
    /// lodgings. The caller reads and validates the item choice against its own
    /// specs and picks the effective row, so variants can swap the row first.
    let applyStatusRow (faction: string option) (lpSpent: int)
                       (row: JsonObject) (rollNode: JsonNode) (item: string)
                       (c: Character) : Character =
        let c = Character.spendLp lpSpent title c
        let c =
            (c, Tables.getStringList "Attribute Bonus" row)
            ||> List.fold (fun c attr -> Character.raiseAttribute attr 1 c)
        let c =
            (c, Tables.getStringList "skills" row)
            ||> List.fold (fun c skill ->
                let _, c' = Character.trainSkill skill 1 "E" c
                c')
        let c = Character.earningsFloor (Tables.getInt "earnings" row) c
        let status = Tables.getString "status" row
        let c = { c with socialStatus = Some status }
        let equip = equipmentRow faction status
        let c = Character.addEquipment item c
        let c = Character.addEquipment (Tables.getString "Apparel" equip) c
        let lodgings = Tables.getString "Rented Lodgins" equip
        let c = Character.addEquipment $"Lodgings: {lodgings}" c
        let rollText = renderNode rollNode
        Character.log $"Social status: {status} (rolled {rollText})" c

    /// The standard apply for the variants that use the status row as
    /// rolled/picked and only add extras afterwards (core, Capitol, Whitestar).
    /// Returns the status row (for the extras) and the character.
    let applyStandard (faction: string option) (c: Character) (input: DecisionInput) : JsonObject * Character =
        let result =
            input.result
            |> Option.defaultWith (fun () -> decisionError "Roll or pick a result first.")
        let choiceMap = toChoiceMap input.choices
        let status = Tables.getString "status" result
        let item = readChoice choiceMap "item" (Some (itemSpec faction status))
        let row = asObj result.["data"]
        let c = applyStatusRow faction input.lpSpent row result.["roll"] item c
        row, c

    // ------------------------------------------------------------------
    // The core decision
    // ------------------------------------------------------------------

    let decision : Decision =
        { Decision.baseDecision "d3" title corePrompt with
            canRoll = true
            options = Some (fun _ -> optionsFor None)
            roll = Some (fun ctx -> makeRollResult None ctx.rng)
            pick = Some (fun _ optionId -> makePickResult None optionId)
            choices = Some (fun ctx -> specsFor None ctx.state.result)
            apply = fun c input -> applyStandard None c input |> snd }
