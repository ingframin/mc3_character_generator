namespace MC3.Engine.Decisions

open System
open System.Text.Json.Nodes
open MC3.Engine

/// <summary>
/// Decision 5: Education — Mishima variant (faction source book).
///
/// Port of d5_mishima_education.py. Education rolls 2d6 on the caste's own
/// table (commoner/samurai); Faceless characters always get "Grew Up On The
/// Streets"; 1 LP picks from the own caste's table only. The Mishiman
/// Adolescent Event Table replaces the core one (via the character's event
/// faction, which the shared withEventsCore already routes).
///
/// Choices, apply, re-rolls, the free-method pending pick and the
/// Brotherhood/Heretic extra actions are the core ones (D5Education).
/// </summary>
module D5MishimaEducation =

    let prompt =
        "Roll 2d6 on your caste's Mishiman Education Table (Faceless: " +
        "always 'Grew Up On The Streets'). One Life point picks a result " +
        "from your own caste's table. Afterwards roll 2d20 on the Mishiman " +
        "Adolescent Event Table (one Life point re-rolls)."

    /// The caste's own education table (commoner unless the caste is known).
    let private table (c: Character) : JsonArray =
        Tables.educationMishimaTable (Character.caste c |> Option.defaultValue "commoner")

    /// A Mishima education stat block: the faction book's own blocks first,
    /// then the core table's.
    let private blockFor (name: string) : JsonObject =
        let own =
            Tables.educationMishimaBlocks ()
            |> Seq.tryPick (fun item ->
                match item with
                | :? JsonObject as b when Tables.getString "description" b = name -> Some b
                | _ -> None)
        match own with
        | Some b -> b
        | None ->
            match Tables.educationByName name with
            | Some b -> b
            | None -> decisionError $"Unknown education: {name}"

    /// Whether a table row is a meta row ("Pick Result From ...").
    let private isMetaName (name: string) : bool =
        name.ToLowerInvariant().StartsWith("pick result from")

    /// Faceless characters always grow up on the streets, whatever was rolled.
    let private facelessOverride (c: Character) (resolved: JsonObject) : JsonObject =
        if c.socialStatus = Some "Commoner: Faceless" then
            resolved.["name"] <- JsonBuild.strNode "Grew Up On The Streets"
            resolved.["data"] <- (blockFor "Grew Up On The Streets").DeepClone()
        resolved

    /// Resolve a 2d6 roll on the caste's table. A meta row re-picks a random
    /// real row of the same table.
    let private resolveMishima (ctx: DecisionContext) (roll: int) : JsonObject =
        let rows = table ctx.character
        let row =
            Tables.findRow rows roll
            |> Option.defaultWith (fun () ->
                decisionError $"No education for roll {roll} on your caste's table")
        let row, name =
            let name = Tables.getString "education" row
            if isMetaName name then
                let others =
                    rows
                    |> Seq.choose (fun item ->
                        match item with
                        | :? JsonObject as r when not (isMetaName (Tables.getString "education" r)) -> Some r
                        | _ -> None)
                    |> Seq.toList
                let picked = Dice.pick ctx.rng others
                picked, Tables.getString "education" picked
            else
                row, name
        let resolved =
            D5Education.newResult
                (Character.caste ctx.character)
                (Some (Tables.getInt "roll" row))
                name
                (blockFor name)
        facelessOverride ctx.character resolved

    let private roll (ctx: DecisionContext) : JsonObject =
        D5Education.withEventsCore ctx (resolveMishima ctx (Dice.d6 ctx.rng + Dice.d6 ctx.rng))

    /// The Mishima table has no columns, so a roll target rolls the same 2d6.
    let private rollTarget (ctx: DecisionContext) (_: string) : JsonObject =
        roll ctx

    let private pick (ctx: DecisionContext) (optionId: string) : JsonObject =
        let name = optionId
        let row =
            table ctx.character
            |> Seq.tryPick (fun item ->
                match item with
                | :? JsonObject as r when Tables.getString "education" r = name -> Some r
                | _ -> None)
        let roll = row |> Option.map (fun r -> Tables.getInt "roll" r)
        let resolved = D5Education.newResult (Character.caste ctx.character) roll name (blockFor name)
        resolved.["picked"] <- JsonBuild.boolNode true
        let resolved = facelessOverride ctx.character resolved
        D5Education.withEventsCore ctx resolved

    let private options (ctx: DecisionContext) : OptionItem list =
        let casteText = Character.caste ctx.character |> Option.defaultValue "None"
        let rollOption = {
            id = "roll"
            label = "Roll on your caste's education table"
            lp = 1
            action = "roll"
            note = None }
        let pickOptions =
            table ctx.character
            |> Seq.choose (fun item -> match item with :? JsonObject as r -> Some r | _ -> None)
            |> Seq.map (fun row -> Tables.getString "education" row)
            |> Seq.filter (fun name -> not (isMetaName name))
            |> Seq.distinct
            |> Seq.map (fun name ->
                { id = name
                  label = $"{name} ({casteText})"
                  lp = 1
                  action = "pick"
                  note = None })
            |> Seq.toList
        let brotherhoodOption = {
            id = "Brotherhood Apprenticeship"
            label = "Brotherhood Apprenticeship (GM discretion; replaces Taught By A Sage / Temple Upbringing)"
            lp = 1
            action = "pick"
            note = None }
        [ rollOption ] @ pickOptions @ [ brotherhoodOption ]

    /// Decision 5 on the Mishima caste education tables.
    let decision : Decision =
        { Decision.baseDecision "d5" D5Education.title prompt with
            pendingPrompt = D5Education.pendingPrompt
            canRoll = true
            options = Some options
            rerolls = Some D5Education.coreRerolls
            extraActions = Some D5Education.coreExtraActions
            choices = Some (fun ctx -> D5Education.coreChoiceSpecs ctx.character ctx.state.result)
            pendingPick = Some D5Education.pendingPickCore
            pendingOptions = Some D5Education.pendingOptionsCore
            roll = Some roll
            rollTarget = Some rollTarget
            pick = Some pick
            pickPending = Some D5Education.pickPendingCore
            reroll = Some D5Education.coreReroll
            runExtra = Some D5Education.coreRunExtra
            apply = fun c input -> D5Education.applyCore D5Education.coreChoiceSpecs input.result D5Education.title c input }
