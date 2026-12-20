namespace MC3.Engine.Decisions

open System
open System.Text.Json.Nodes
open MC3.Engine

/// <summary>
/// Decision 5: Education — Capitol variant (faction source book).
///
/// Port of d5_capitol_education.py. The Capitol Education Table (same LP costs
/// as core) with two new options — Streetwise (a 1d6 sub-table) and Athletic
/// Scholarship — and the Capitol Adolescent Event Table (via the character's
/// event faction, which the shared withEventsCore already routes).
///
/// NOTE: Tables.educationNamesCapitol() cannot be used here — it casts
/// education_capitol_names.json to a JsonArray, but that file is a JSON object
/// ({columns, streetwise_table}). The names object is loaded directly instead.
/// </summary>
module D5CapitolEducation =

    let prompt =
        "Roll 1d6 on Column A of the Capitol Education Table. One Life " +
        "point picks (or rolls) from Column A or B; two Life points pick " +
        "(or roll) from Column C. Afterwards roll 2d20 on the Capitol " +
        "Adolescent Event Table (one Life point re-rolls)."

    /// The Capitol names object: {columns: [...], streetwise_table: [...]}.
    /// Loaded directly because Tables.educationNamesCapitol() mis-casts the
    /// file to a JsonArray.
    let private namesObj () : JsonObject =
        match Tables.load "education_capitol_names.json" with
        | :? JsonObject as obj -> obj
        | _ -> decisionError "education_capitol_names.json is not a JSON object"

    let private columns () : JsonArray = D5Education.getArray "columns" (namesObj ())

    let private streetwiseTable () : JsonArray = D5Education.getArray "streetwise_table" (namesObj ())

    /// A Capitol education stat block: the faction book's own blocks first,
    /// then the core table's.
    let private blockFor (name: string) : JsonObject =
        let own =
            Tables.educationCapitolBlocks ()
            |> D5Education.tableRows
            |> List.tryFind (fun b -> Tables.getString "description" b = name)
        match own with
        | Some b -> b
        | None ->
            match Tables.educationByName name with
            | Some b -> b
            | None -> decisionError $"Unknown education: {name}"

    let private isMetaName (name: string) : bool =
        name.ToLowerInvariant().StartsWith("pick result from")

    /// Resolve a roll on a Capitol column. A meta row ("Pick Result From
    /// Column A") re-picks a random low row and reads its column A name.
    /// "Streetwise" rolls a sub-table and records the sub-options.
    let private resolveCapitol (ctx: DecisionContext) (column: string) (roll: int) : JsonObject =
        let cols = D5Education.tableRows (columns ())
        let row =
            cols
            |> List.tryFind (fun r -> Tables.getInt "roll" r = roll)
            |> Option.defaultWith (fun () -> decisionError $"No education for roll {roll}")
        let row, name, roll =
            let name = Tables.getString column row
            if isMetaName name then
                let others = cols |> List.filter (fun r -> Tables.getInt "roll" r <= 5)
                let picked = Dice.pick ctx.rng others
                picked, Tables.getString "A" picked, Tables.getInt "roll" picked
            else
                row, name, roll
        if name = "Streetwise" then
            let subTable = D5Education.tableRows (streetwiseTable ())
            let subRoll = Dice.d6 ctx.rng
            let srow =
                Tables.findRow (streetwiseTable ()) subRoll
                |> Option.defaultWith (fun () -> decisionError $"No Streetwise row for roll {subRoll}")
            let subName = Tables.getString "education" srow
            let subOptions =
                subTable
                |> List.map (fun r -> Tables.getString "education" r)
                |> List.distinct
            let resolved =
                D5Education.newResult (Some column) (Some roll) $"Streetwise ({subName})" (blockFor subName)
            resolved.["sub_roll"] <- JsonBuild.intNode subRoll
            resolved.["sub_name"] <- JsonBuild.strNode subName
            resolved.["sub_options"] <- JsonBuild.strListNode subOptions
            resolved
        else
            D5Education.newResult (Some column) (Some roll) name (blockFor name)

    let private roll (ctx: DecisionContext) : JsonObject =
        D5Education.withEventsCore ctx (resolveCapitol ctx "A" (Dice.d6 ctx.rng))

    let private rollTarget (ctx: DecisionContext) (target: string) : JsonObject =
        D5Education.withEventsCore ctx (resolveCapitol ctx target (Dice.d6 ctx.rng))

    let private pick (ctx: DecisionContext) (optionId: string) : JsonObject =
        let sep = optionId.IndexOf('|')
        let column = if sep < 0 then optionId else optionId.Substring(0, sep)
        let name = if sep < 0 then "" else optionId.Substring(sep + 1)
        let roll =
            D5Education.tableRows (columns ())
            |> List.tryFind (fun r -> Tables.getString column r = name)
            |> Option.map (fun r -> Tables.getInt "roll" r)
            |> Option.defaultWith (fun () -> decisionError $"Unknown education: {name}")
        D5Education.withEventsCore ctx (resolveCapitol ctx column roll)

    let private options (ctx: DecisionContext) : OptionItem list =
        let rollOptions = [
            { id = "B"; label = "Roll on Column B"; lp = 1; action = "roll"; note = None }
            { id = "C"; label = "Roll on Column C"; lp = 2; action = "roll"; note = None } ]
        let pickOptions =
            [ "A", 1; "B", 1; "C", 2 ]
            |> List.collect (fun (column, cost) ->
                D5Education.tableRows (columns ())
                |> List.map (fun row -> Tables.getString column row)
                |> List.filter (fun name -> not (isMetaName name))
                |> List.map (fun name ->
                    { id = $"{column}|{name}"
                      label = $"{name} (Column {column})"
                      lp = cost
                      action = "pick"
                      note = None }))
        rollOptions @ pickOptions

    /// The core specs with the Streetwise sub-pick inserted first when the
    /// result rolled Streetwise.
    let private capitolChoiceSpecs (c: Character) (result: JsonObject option) : ChoiceSpec list =
        let specs = D5Education.coreChoiceSpecs c result
        match result with
        | Some res when D5Education.jsonTruthy (res.["sub_options"]) ->
            let streetwiseSpec = {
                Choices.defaultSpec with
                    name = "streetwise_sub"
                    label = "Streetwise education (pick or keep the roll)"
                    kind = ChoiceKind.Select
                    count = Some 1
                    options = Tables.getStringList "sub_options" res }
            streetwiseSpec :: specs
        | _ -> specs

    /// Apply: a Streetwise result first resolves the sub-pick (the player's
    /// choice, or the rolled sub-name), then the core apply runs on the
    /// adjusted result.
    let private apply (c: Character) (input: DecisionInput) : Character =
        let result =
            input.result
            |> Option.defaultWith (fun () -> decisionError "Roll or pick a result first.")
        if D5Education.jsonTruthy (result.["sub_options"]) then
            let subOptions = Tables.getStringList "sub_options" result
            let chosenRaw =
                match Map.tryFind "streetwise_sub" input.choices with
                | Some (:? JsonValue as v) ->
                    match v.TryGetValue<string>() with
                    | true, s -> s
                    | false, _ -> ""
                | _ -> ""
            let chosen =
                if String.IsNullOrEmpty chosenRaw then Tables.getString "sub_name" result
                else chosenRaw
            if not (List.contains chosen subOptions) then
                decisionError $"Invalid streetwise option: {chosen}"
            let adjusted = D5Education.cloneResult result
            adjusted.["name"] <- JsonBuild.strNode $"Streetwise ({chosen})"
            adjusted.["data"] <- (blockFor chosen).DeepClone()
            // specs validate against the result the player saw (input.result);
            // the stat block applies the adjusted result
            D5Education.applyCore capitolChoiceSpecs input.result D5Education.title c { input with result = Some adjusted }
        else
            D5Education.applyCore capitolChoiceSpecs input.result D5Education.title c input

    /// Decision 5 on the Capitol Education Table.
    let decision : Decision =
        { Decision.baseDecision "d5" D5Education.title prompt with
            pendingPrompt = D5Education.pendingPrompt
            canRoll = true
            options = Some options
            rerolls = Some D5Education.coreRerolls
            extraActions = Some D5Education.coreExtraActions
            choices = Some (fun ctx -> capitolChoiceSpecs ctx.character ctx.state.result)
            pendingPick = Some D5Education.pendingPickCore
            pendingOptions = Some D5Education.pendingOptionsCore
            roll = Some roll
            rollTarget = Some rollTarget
            pick = Some pick
            pickPending = Some D5Education.pickPendingCore
            reroll = Some D5Education.coreReroll
            runExtra = Some D5Education.coreRunExtra
            apply = apply }
