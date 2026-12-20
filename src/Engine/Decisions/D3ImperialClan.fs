namespace MC3.Engine.Decisions

open System
open System.Text.Json.Nodes
open MC3.Engine

/// <summary>
/// Decision 3, Imperial variant (d3_imperial_clan.py): the Clan Table replaces
/// Decisions 3 and 4. The 1d20 clan roll and the clan's own 1d20 Family Table
/// give the family, its Social Standing (1-6, recorded as a status name so
/// ranks and prerequisites keep working) and its Earnings Rating, then the
/// clan's attribute bonuses, two of its three skills and one trapping. One Life
/// point picks a clan; one Life point buys the core family, and an affiliated
/// family is free. Decision 4 then chooses the lodgings setting.
///
/// This variant is self-contained (the Python original subclasses Decision
/// directly, not D3SocialStatus), so it is built from Decision.baseDecision and
/// reuses only the low-level readers in D3SocialStatus.
/// </summary>
module D3ImperialClan =

    let private faction = Some "Imperial"

    let private prompt =
        "Roll 1d20 on the Clan Table, then 1d20 on your clan's Family " +
        "Table: your family sets your Social Standing and Earnings Rating, " +
        "and the clan gives three attribute bonuses, training in two of its " +
        "three skills and one trapping. One Life point picks a clan " +
        "(including the Choose One result); one Life point makes you core " +
        "family, an affiliated family is free."

    /// The family data of a clan result: the Family Table row's outcome.
    type private FamilyInfo = {
        familyRoll: int option
        family: string
        coreFamily: bool
        standing: int
        earnings: int
    }

    // ------------------------------------------------------------------
    // Table access
    // ------------------------------------------------------------------

    let private clanRows () : JsonObject list =
        Tables.imperialClans() |> D3SocialStatus.toObjList

    let private clanNames () : string list =
        clanRows ()
        |> List.map (fun row -> Tables.getString "clan" row)
        |> List.filter (fun name -> name <> "Choose One")

    let private clanEntry (clan: string) : JsonObject =
        Tables.imperialClan (Some clan)
        |> Option.defaultWith (fun () -> decisionError $"Unknown Imperial clan: {clan}")

    let private familyTableRows (entry: JsonObject) : JsonObject list =
        match entry.["family_table"] with
        | :? JsonArray as arr -> D3SocialStatus.toObjList arr
        | _ -> []

    let private rowForRoll (rows: JsonObject list) (roll: int) : JsonObject =
        rows
        |> List.tryFind (fun row -> Tables.coversRoll row roll)
        |> Option.defaultWith (fun () -> decisionError $"No clan table row for roll {roll}")

    // ------------------------------------------------------------------
    // Result building
    // ------------------------------------------------------------------

    /// The family data of a Family Table row, as stored in the result.
    let private familyData (row: JsonObject) (roll: int option) : JsonObject =
        let obj = JsonObject()
        match roll with
        | Some r -> obj.["family_roll"] <- JsonBuild.intNode r
        | None -> obj.["family_roll"] <- null
        obj.["family"] <- JsonBuild.strNode (Tables.getString "family" row)
        obj.["core_family"] <- JsonBuild.boolNode (D3SocialStatus.getBool "core" row)
        obj.["standing"] <- JsonBuild.intNode (Tables.getInt "standing" row)
        obj.["earnings"] <- JsonBuild.intNode (Tables.getInt "earnings" row)
        obj

    /// Copy every key of source into target (deep-cloning the values).
    let private mergeInto (target: JsonObject) (source: JsonObject) : unit =
        for kvp in source do
            target.[kvp.Key] <- (if isNull kvp.Value then null else kvp.Value.DeepClone())

    /// Roll 1d20 on the clan's Family Table.
    let private rollFamily (rng: Random) (clan: string) : JsonObject =
        let rows = familyTableRows (clanEntry clan)
        let roll = Dice.d20 rng
        familyData (rowForRoll rows roll) (Some roll)

    /// The result of a clan roll or pick: the clan plus its rolled family.
    let private clanResult (rng: Random) (clan: string) (roll: int option) (picked: bool) : JsonObject =
        let obj = JsonObject()
        match roll with
        | Some r -> obj.["roll"] <- JsonBuild.intNode r
        | None -> obj.["roll"] <- null
        obj.["clan"] <- JsonBuild.strNode clan
        mergeInto obj (rollFamily rng clan)
        if picked then
            obj.["picked"] <- JsonBuild.boolNode true
        obj

    /// The clan's core family, or its unnamed affiliated family.
    let private familyRowFor (clan: string) (core: bool) : JsonObject option =
        let rows = familyTableRows (clanEntry clan)
        if core then
            rows |> List.tryFind (fun row -> D3SocialStatus.getBool "core" row)
        else
            match rows |> List.tryFind (fun row -> (Tables.getString "family" row).Contains("Affiliated")) with
            | Some row -> Some row
            | None -> rows |> List.tryFind (fun row -> not (D3SocialStatus.getBool "core" row))

    // ------------------------------------------------------------------
    // Reading the recorded input
    // ------------------------------------------------------------------

    let private familyInfoOf (obj: JsonObject) : FamilyInfo = {
        familyRoll = D3SocialStatus.getIntOpt "family_roll" obj
        family = Tables.getString "family" obj
        coreFamily = D3SocialStatus.getBool "core_family" obj
        standing = Tables.getInt "standing" obj
        earnings = Tables.getInt "earnings" obj
    }

    /// Raw readers for the clan choices, which the Python original reads with
    /// fallbacks rather than strict spec validation.
    let private rawStringList (choices: Map<string, JsonNode>) (name: string) : string list =
        match Map.tryFind name choices with
        | Some (:? JsonArray as arr) ->
            arr
            |> Seq.choose (fun item ->
                match item with
                | :? JsonValue as v ->
                    match v.TryGetValue<string>() with
                    | true, s -> Some s
                    | false, _ -> None
                | _ -> None)
            |> Seq.toList
        | Some (:? JsonValue as v) ->
            match v.TryGetValue<string>() with
            | true, s -> [ s ]
            | false, _ -> []
        | _ -> []

    let private rawString (choices: Map<string, JsonNode>) (name: string) : string option =
        match Map.tryFind name choices with
        | Some (:? JsonValue as v) ->
            match v.TryGetValue<string>() with
            | true, s -> Some s
            | false, _ -> None
        | _ -> None

    /// The clan and family of the recorded result, resolving a Choose One roll
    /// through the player's clan choice.
    let private chosenClanAndFamily (result: JsonObject) (choiceMap: ChoiceMap) : string * FamilyInfo =
        if D3SocialStatus.getBool "choose_one" result then
            let clan =
                D3SocialStatus.readChoice choiceMap "clan"
                    (Some { Choices.defaultSpec with name = "clan"; options = clanNames () })
            let families = D3SocialStatus.asObj result.["families"]
            clan, familyInfoOf (D3SocialStatus.asObj families.[clan])
        else
            Tables.getString "clan" result, familyInfoOf result

    /// The two skills and the trapping. A clan the player chose on a Choose
    /// One result falls back to the clan's own first entries.
    let private clanChoices (entry: JsonObject) (choices: Map<string, JsonNode>) : string list * string =
        let entrySkills = Tables.getStringList "skills" entry
        let entryTrappings = Tables.getStringList "trappings" entry
        let chosen = rawStringList choices "clan_skills" |> List.filter (fun s -> List.contains s entrySkills)
        let skills =
            (chosen, entrySkills)
            ||> List.fold (fun acc skill ->
                if List.length acc >= 2 then acc
                elif List.contains skill acc then acc
                else acc @ [ skill ])
            |> List.truncate 2
        let trapping =
            match rawString choices "trapping" with
            | Some t when List.contains t entryTrappings -> t
            | _ ->
                entryTrappings
                |> List.tryHead
                |> Option.defaultWith (fun () -> decisionError "Clan has no trappings")
        skills, trapping

    /// The apparel of a Social Standing status from the Imperial equipment table.
    let private apparel (status: string) : string =
        D3SocialStatus.equipRows faction
        |> List.tryFind (fun row -> Tables.getString "status" row = status)
        |> Option.map (fun row -> Tables.getString "Apparel" row)
        |> Option.defaultValue ""

    // ------------------------------------------------------------------
    // Choice specs
    // ------------------------------------------------------------------

    let private specsFor (result: JsonObject option) : ChoiceSpec list =
        match result with
        | None -> []
        | Some r ->
            if D3SocialStatus.getBool "choose_one" r then
                [ { Choices.defaultSpec with
                      name = "clan"
                      label = "Rolled Choose One on the Clan Table: pick clan"
                      kind = ChoiceKind.Select
                      count = Some 1
                      options = clanNames () } ]
            else
                let entry = clanEntry (Tables.getString "clan" r)
                [ { Choices.defaultSpec with
                      name = "clan_skills"
                      label = "Clan training: one rank in two of the three skills"
                      kind = ChoiceKind.Multi
                      count = Some 2
                      options = Tables.getStringList "skills" entry }
                  { Choices.defaultSpec with
                      name = "trapping"
                      label = "Clan trappings: pick one"
                      kind = ChoiceKind.Select
                      count = Some 1
                      options = Tables.getStringList "trappings" entry } ]

    // ------------------------------------------------------------------
    // Applying
    // ------------------------------------------------------------------

    let private applyImperial (c: Character) (input: DecisionInput) : Character =
        let c = Character.spendLp input.lpSpent D3SocialStatus.title c
        let result =
            input.result
            |> Option.defaultWith (fun () -> decisionError "Roll or pick a result first.")
        let choiceMap = D3SocialStatus.toChoiceMap input.choices
        let clan, family = chosenClanAndFamily result choiceMap
        let entry = clanEntry clan
        let skills, trapping = clanChoices entry input.choices

        let c =
            (c, Tables.getStringList "attributes" entry)
            ||> List.fold (fun c attribute -> Character.raiseAttribute attribute 1 c)
        let c =
            match entry.["attribute_adjust"] with
            | :? JsonObject as adjust ->
                (c, adjust)
                ||> Seq.fold (fun c kvp ->
                    let delta =
                        match kvp.Value with
                        | :? JsonValue as v ->
                            match v.TryGetValue<int>() with
                            | true, i -> i
                            | false, _ -> 0
                        | _ -> 0
                    let c = Character.raiseAttribute kvp.Key delta c
                    Character.log $"Clan {clan}: {kvp.Key} {D3SocialStatus.signed delta}" c)
            | _ -> c
        let c =
            (c, skills)
            ||> List.fold (fun c skill ->
                let _, c' = Character.trainSkill skill 1 "E" c
                c')
        let c = Character.addEquipment trapping c
        let c = Character.earningsFloor family.earnings c
        let statusString = $"Social Standing {family.standing}"
        let c = Character.setStatus statusString c
        let c = Character.addEquipment (apparel statusString) c

        let c = Character.setClan clan family.family family.coreFamily c
        let regiment = D3SocialStatus.getStringOpt "regiment" entry
        let runeMagic = D3SocialStatus.getBool "rune_magic" entry
        let c = { c with imperial = { c.imperial with clanRegiment = regiment; runeMagic = runeMagic } }
        let assets =
            if family.coreFamily then Tables.getInt "assets_core" entry
            else Tables.getInt "assets" entry
        let c =
            [ 1 .. assets ]
            |> List.fold (fun c _ -> Character.addAssets $"Assets from Clan {clan}" c) c
        let c =
            match D3SocialStatus.getStringOpt "granted_talent" entry with
            | Some talent when not (String.IsNullOrEmpty talent) -> Talents.gain c talent
            | _ -> c
        let c =
            match D3SocialStatus.getStringOpt "enemy" entry with
            | Some enemy when not (String.IsNullOrEmpty enemy) -> Character.log $"Clan {clan}: {enemy} is an Enemy" c
            | _ -> c
        let c =
            if c.imperial.runeMagic then Character.log $"Clan {clan}: you may learn Rune Magic" c
            else c
        let c =
            match regiment with
            | Some r when not (String.IsNullOrEmpty r) -> Character.log $"Clan {clan} may join the {r}" c
            | _ -> c

        let source =
            match family.familyRoll with
            | None -> "picked"
            | Some r -> $"roll {r}"
        let rollText = D3SocialStatus.renderNode result.["roll"]
        let special = Tables.getString "special" entry
        let c = Character.log $"Clan: {clan} (Clan Table {rollText}), family: {family.family} ({source})" c
        let c = Character.log $"Social standing {family.standing}, Earnings Rating {family.earnings}" c
        Character.log $"Clan {clan}: {special}" c

    // ------------------------------------------------------------------
    // The decision
    // ------------------------------------------------------------------

    let private isPendingFamilyPick (ctx: DecisionContext) : bool =
        ctx.character.free
        && (match ctx.state.result with
            | Some r -> Tables.getString "stage" r = "family"
            | None -> false)

    let decision : Decision =
        { Decision.baseDecision "d3" D3SocialStatus.title prompt with
            canRoll = true
            pendingPrompt = "Choose your family"
            options = Some (fun _ ->
                clanRows ()
                |> List.filter (fun row -> Tables.getString "clan" row <> "Choose One")
                |> List.map (fun row ->
                    let clan = Tables.getString "clan" row
                    let rollText = D3SocialStatus.renderNode row.["roll"]
                    { id = $"clan|{clan}"
                      label = $"Clan {clan} (Clan Table {rollText})"
                      lp = 1
                      action = "pick"
                      note = None }))
            roll = Some (fun ctx ->
                let roll = Dice.d20 ctx.rng
                let row = rowForRoll (clanRows ()) roll
                if Tables.getString "clan" row = "Choose One" then
                    let families = JsonObject()
                    for name in clanNames () do
                        families.[name] <- rollFamily ctx.rng name
                    let obj = JsonObject()
                    obj.["roll"] <- JsonBuild.intNode roll
                    obj.["clan"] <- null
                    obj.["choose_one"] <- JsonBuild.boolNode true
                    obj.["families"] <- families
                    obj
                else
                    clanResult ctx.rng (Tables.getString "clan" row) (Some roll) false)
            pick = Some (fun ctx optionId ->
                let index = optionId.IndexOf('|')
                let clan = if index < 0 then optionId else optionId.Substring(index + 1)
                if not (List.contains clan (clanNames ())) then
                    decisionError $"Unknown Imperial clan: {clan}"
                if ctx.character.free then
                    // the free method: the family is picked from the clan's
                    // Family Table as a pending pick, not rolled here
                    let obj = JsonObject()
                    obj.["roll"] <- null
                    obj.["clan"] <- JsonBuild.strNode clan
                    obj.["picked"] <- JsonBuild.boolNode true
                    obj.["stage"] <- JsonBuild.strNode "family"
                    obj
                else
                    clanResult ctx.rng clan None true)
            extraActions = Some (fun ctx ->
                match ctx.state.result with
                | None -> []
                | Some result ->
                    if D3SocialStatus.getBool "choose_one" result || isPendingFamilyPick ctx then
                        []
                    else
                        let clan = Tables.getString "clan" result
                        let core = D3SocialStatus.getBool "core_family" result
                        if core && (familyRowFor clan false).IsSome then
                            [ { id = "affiliated_family"
                                label = "Belong to an affiliated family (free)"
                                lp = 0 } ]
                        elif not core && (familyRowFor clan true).IsSome then
                            [ { id = "core_family"
                                label = "Belong to the core family (1 Life point)"
                                lp = 1 } ]
                        else
                            [])
            runExtra = Some (fun ctx extraId ->
                let result =
                    ctx.state.result
                    |> Option.defaultWith (fun () -> decisionError "Roll or pick a clan first")
                if D3SocialStatus.getBool "choose_one" result then
                    decisionError "Roll or pick a clan first"
                if extraId <> "core_family" && extraId <> "affiliated_family" then
                    decisionError $"Unknown action: {extraId}"
                let clan = Tables.getString "clan" result
                match familyRowFor clan (extraId = "core_family") with
                | None -> decisionError $"Clan {clan} has no such family"
                | Some row ->
                    let r = D3SocialStatus.cloneObj result
                    mergeInto r (familyData row None)
                    r.["family_picked"] <- JsonBuild.boolNode true
                    Some r)
            pendingPick = Some isPendingFamilyPick
            pendingOptions = Some (fun ctx ->
                match ctx.state.result with
                | None -> []
                | Some result ->
                    let clan = Tables.getString "clan" result
                    familyTableRows (clanEntry clan)
                    |> List.map (fun row ->
                        let kind =
                            if D3SocialStatus.getBool "core" row then "core family"
                            else "affiliated family"
                        let family = Tables.getString "family" row
                        let standing = Tables.getInt "standing" row
                        let earnings = Tables.getInt "earnings" row
                        { id = $"family|{family}"
                          label = $"{family} ({kind}, Social Standing {standing}, Earnings {earnings})"
                          lp = 0
                          action = "pick"
                          note = None }))
            pickPending = Some (fun ctx optionId ->
                let result =
                    ctx.state.result
                    |> Option.defaultWith (fun () -> decisionError "Roll or pick a clan first")
                let separator = optionId.IndexOf('|')
                let kind = if separator < 0 then optionId else optionId.Substring(0, separator)
                let name = if separator < 0 then "" else optionId.Substring(separator + 1)
                if kind <> "family" || String.IsNullOrEmpty name then
                    decisionError $"Unknown family: {optionId}"
                let clan = Tables.getString "clan" result
                let rows = familyTableRows (clanEntry clan)
                match rows |> List.tryFind (fun row -> Tables.getString "family" row = name) with
                | None -> decisionError $"Unknown family: {name}"
                | Some row ->
                    let r = D3SocialStatus.cloneObj result
                    mergeInto r (familyData row None)
                    r.Remove("stage") |> ignore
                    r)
            choices = Some (fun ctx -> specsFor ctx.state.result)
            apply = applyImperial }
