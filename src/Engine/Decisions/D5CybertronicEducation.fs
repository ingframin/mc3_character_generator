namespace MC3.Engine.Decisions

open System
open System.Text.Json.Nodes
open MC3.Engine

/// <summary>
/// Decision 5: Education — Cybertronic variant (faction source book).
///
/// Port of d5_cybertronic_education.py. Education depends on the Pillar, so
/// 1d6 is rolled on the Cybertronic Education Table row of the character's
/// AEM, RDM or SWI column; the results themselves are the core book's.
/// Cybertronic characters ignore the Career entry of an Education (the Primary
/// Career comes from the Pillar instead). VACs roll the core book's Adolescent
/// Event Table, TIFFs the TIFF Adolescent Event Table.
/// </summary>
module D5CybertronicEducation =

    let prompt =
        "Roll 1d6 on your Pillar's column of the Cybertronic Education " +
        "Table. One Life point picks a result from that column (two " +
        "points for Managerial Education, Post-Graduate Technical, " +
        "Creative Education or Officer Trained). The Career entry of an " +
        "Education is ignored. Afterwards VACs roll 2d20 on the core " +
        "Adolescent Event Table and TIFFs on the TIFF Adolescent Event " +
        "Table (one Life point re-rolls)."

    /// The results that cost two Life points to pick.
    let private twoLifePoints =
        set [ "Managerial Education"; "Post-Graduate Technical"
              "Creative Education"; "Officer Trained" ]

    /// The character's Pillar (AEM, RDM or SWI); Decision 3 must have run.
    let private pillar (c: Character) : string =
        match c.cybertronic.pillar with
        | Some p -> p
        | None -> decisionError "Your Pillar is not established: resolve Decision 3 first"

    let private rows (c: Character) : JsonArray =
        Tables.educationCybertronicTable (pillar c)

    /// A Cybertronic education stat block, from the core table. The book's
    /// spelling "Post-Graduate Technical" differs from the core table's own.
    let private blockFor (name: string) : JsonObject =
        let aliased =
            match name with
            | "Post-Graduate Technical" -> "Post Graduate Technical"
            | _ -> name
        match Tables.educationByName aliased with
        | Some b -> b
        | None -> decisionError $"Unknown education: {name}"

    /// Resolve a roll on the Pillar's column to a result. An explicit name
    /// (a pick) overrides the row's own education name.
    let private resolved (ctx: DecisionContext) (roll: int) (name: string option) : JsonObject =
        let pillarText = pillar ctx.character
        let row =
            Tables.findRow (rows ctx.character) roll
            |> Option.defaultWith (fun () ->
                decisionError $"No education for roll {roll} on the {pillarText} table")
        let name = name |> Option.defaultValue (Tables.getString "education" row)
        D5Education.newResult
            (Some pillarText)
            (Some (Tables.getInt "roll" row))
            name
            (blockFor name)

    /// VACs roll the core book's adolescent table, TIFFs the TIFF table.
    let private rollAdolescentCyber (ctx: DecisionContext) : int * JsonObject =
        let roll = Dice.d20 ctx.rng + Dice.d20 ctx.rng
        if ctx.character.cybertronic.employeeType = Some "TIFF" then
            roll, Tables.adolescentEventTiff roll
        else
            roll, Tables.adolescentEventFor None roll

    /// The same tables the rolls use, for the free method's event pick.
    let private eventRowsCyber (ctx: DecisionContext) : JsonArray =
        if ctx.character.cybertronic.employeeType = Some "TIFF" then
            Tables.adolescentEventTiffTable ()
        else
            Tables.adolescentEventTable None

    let private options (ctx: DecisionContext) : OptionItem list =
        let pillarText = pillar ctx.character
        D5Education.tableRows (rows ctx.character)
        |> List.map (fun row -> Tables.getString "education" row)
        |> List.distinct
        |> List.map (fun name ->
            let lp = if Set.contains name twoLifePoints then 2 else 1
            { id = name
              label = $"{name} ({pillarText} column)"
              lp = lp
              action = "pick"
              note = None })

    let private roll (ctx: DecisionContext) : JsonObject =
        D5Education.withEventsWith rollAdolescentCyber ctx (resolved ctx (Dice.d6 ctx.rng) None)

    /// The Pillar column is the only column, so a roll target rolls the same 1d6.
    let private rollTarget (ctx: DecisionContext) (_: string) : JsonObject =
        roll ctx

    let private pick (ctx: DecisionContext) (optionId: string) : JsonObject =
        let validIds = options ctx |> List.map (fun o -> o.id) |> Set.ofList
        if not (Set.contains optionId validIds) then
            decisionError $"Unknown education for your Pillar: {optionId}"
        let roll =
            D5Education.tableRows (rows ctx.character)
            |> List.tryFind (fun r -> Tables.getString "education" r = optionId)
            |> Option.map (fun r -> Tables.getInt "roll" r)
            |> Option.defaultWith (fun () -> decisionError $"Unknown education for your Pillar: {optionId}")
        let res = resolved ctx roll (Some optionId)
        res.["picked"] <- JsonBuild.boolNode true
        D5Education.withEventsWith rollAdolescentCyber ctx res

    /// Apply: the Career entry ("Free career") is ignored, then the core apply
    /// runs on the adjusted result.
    let private apply (c: Character) (input: DecisionInput) : Character =
        let result =
            input.result
            |> Option.defaultWith (fun () -> decisionError "Roll or pick a result first.")
        let adjusted = D5Education.cloneResult result
        let blockCopy = (D5Education.resultData result).DeepClone() :?> JsonObject
        blockCopy.Remove("Free career") |> ignore
        adjusted.["data"] <- blockCopy
        let c =
            D5Education.applyCore D5Education.coreChoiceSpecs input.result D5Education.title c
                { input with result = Some adjusted }
        Character.log
            "Cybertronic characters ignore the Career entry of an Education: the Primary Career comes from the Pillar"
            c

    /// Decision 5 on the Cybertronic Education Table (the Pillar's column).
    let decision : Decision =
        { Decision.baseDecision "d5" D5Education.title prompt with
            pendingPrompt = D5Education.pendingPrompt
            canRoll = true
            options = Some options
            rerolls = Some D5Education.coreRerolls
            extraActions = Some D5Education.coreExtraActions
            choices = Some (fun ctx -> D5Education.coreChoiceSpecs ctx.character ctx.state.result)
            pendingPick = Some D5Education.pendingPickCore
            pendingOptions = Some (D5Education.pendingOptionsWith eventRowsCyber)
            roll = Some roll
            rollTarget = Some rollTarget
            pick = Some pick
            pickPending = Some (D5Education.pickPendingWith eventRowsCyber)
            reroll = Some (D5Education.rerollWith rollAdolescentCyber)
            runExtra = Some D5Education.coreRunExtra
            apply = apply }
