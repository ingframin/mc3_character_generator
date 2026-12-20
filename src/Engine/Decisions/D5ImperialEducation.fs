namespace MC3.Engine.Decisions

open System
open System.Text.Json.Nodes
open MC3.Engine

/// <summary>
/// Decision 5: Education — Imperial variant (faction source book).
///
/// Port of d5_imperial_education.py. The clan's own 1d6 Education Table leads
/// to one of the twelve Imperial schools (a Standard and an Elite school in
/// each of six specialities), or to a clan college, which the book plays with
/// the rules of the school of its type and quality (Bartholomew University,
/// Serenity's Military College, Luna Memorial). One Life point buys a Standard
/// school, two an Elite one; Brotherhood Academy and Apprenticeship count as
/// Standard and Elite. A 2d20 roll of 13-20 on the Imperial Adolescent Event
/// Table sends the character to the clan's own Adolescence Events Table.
///
/// Unlike the core table, the Imperial event fields are built in a fresh
/// object and merged, so a re-roll overwrites the previous event's age years
/// instead of accumulating them (the Python original built a fresh `out` dict).
/// </summary>
module D5ImperialEducation =

    let prompt =
        "Roll 1d6 on your clan's Education Table to attend one of the " +
        "Imperial schools (roll on the Standard or the Elite school " +
        "column when the table says so). One Life point selects a " +
        "Standard school, two an Elite one; Brotherhood Academy counts " +
        "as Standard and Brotherhood Apprenticeship as Elite. " +
        "Afterwards roll 2d20 on the Imperial Adolescent Event Table: " +
        "13-20 sends you to your clan's own event table (one Life point " +
        "re-rolls)."

    /// The Brotherhood's own two options, open to every clan on a Choose One:
    /// the option name maps to the core-book education name.
    let private brotherhoodMap =
        Map.ofList [ "Brotherhood Academy", "Brotherhood Educated"
                     "Brotherhood Apprenticeship", "Brotherhood Apprenticeship" ]

    // ------------------------------------------------------------------
    // The school tables
    // ------------------------------------------------------------------

    let private schools () : JsonObject list =
        D5Education.tableRows (Tables.imperialEducationBlocks ())

    let private rawBlock (name: string) : JsonObject option =
        schools () |> List.tryFind (fun b -> Tables.getString "description" b = name)

    let private getStrOpt (key: string) (obj: JsonObject) : string option =
        match obj.[key] with
        | :? JsonValue as v ->
            match v.TryGetValue<string>() with
            | true, s -> Some s
            | false, _ -> None
        | _ -> None

    /// A school's stat block; a clan college (same_as) reuses its parent
    /// school's block under its own name and speciality. The Brotherhood's two
    /// options are core-book educations.
    let private blockFor (name: string) (quality: string) : JsonObject =
        match rawBlock name with
        | Some block ->
            match block.["same_as"] with
            | :? JsonObject as sameAs when sameAs.Count > 0 ->
                let baseName =
                    getStrOpt quality sameAs
                    |> Option.filter (fun s -> s <> "")
                    |> Option.orElse (getStrOpt "Standard" sameAs)
                match baseName with
                | None -> decisionError $"Unknown education: {name}"
                | Some bn ->
                    match rawBlock bn with
                    | None -> decisionError $"Unknown education: {name}"
                    | Some baseBlock ->
                        let merged = baseBlock.DeepClone() :?> JsonObject
                        merged.["description"] <- JsonBuild.strNode name
                        merged.["speciality"] <- JsonBuild.strNode (Tables.getString "speciality" block)
                        merged
            | _ -> block
        | None ->
            let coreName = Map.tryFind name brotherhoodMap |> Option.defaultValue name
            match Tables.educationByName coreName with
            | Some b -> b
            | None -> decisionError $"Unknown education: {name}"

    /// The school of a speciality and quality (for a clan column's speciality
    /// rows, e.g. Bartholomew University).
    let private blockForSpeciality (speciality: string) (quality: string) : JsonObject =
        schools ()
        |> List.tryFind (fun b ->
            Tables.getString "speciality" b = speciality
            && Tables.getString "quality" b = quality)
        |> Option.defaultWith (fun () -> decisionError $"No {quality} {speciality} school")

    /// The schools a player may pick directly (Standard/Elite, not clan
    /// colleges).
    let private pickableSchools () : string list =
        schools ()
        |> List.filter (fun b ->
            let q = Tables.getString "quality" b
            (q = "Standard" || q = "Elite") && isNull (b.["same_as"]))
        |> List.map (fun b -> Tables.getString "description" b)

    /// The character's clan entry; Decision 3 must have run.
    let private clanEntry (c: Character) : JsonObject =
        Tables.imperialClan c.imperial.clan
        |> Option.defaultWith (fun () -> decisionError "Resolve the Clan Table (Decision 3) first")

    let private rowFor (rows: JsonArray) (roll: int) : JsonObject =
        Tables.findRow rows roll
        |> Option.defaultWith (fun () -> decisionError $"No education table row for roll {roll}")

    // ------------------------------------------------------------------
    // Resolving the clan's education table
    // ------------------------------------------------------------------

    /// A "Choose One" cell: a random default school, with the full pick list
    /// recorded so the player can choose another at apply time.
    let private chooseOne (ctx: DecisionContext) (tableRoll: int) : JsonObject =
        let options = pickableSchools () @ [ "Brotherhood Academy"; "Brotherhood Apprenticeship" ]
        let defaultName = Dice.pick ctx.rng options
        let resolved =
            D5Education.newResult (Some "Choose One") (Some tableRoll) defaultName (blockFor defaultName "Standard")
        resolved.["choose_one"] <- JsonBuild.boolNode true
        resolved.["options"] <- JsonBuild.strListNode options
        resolved

    /// Roll on a clan's Standard or Elite school column. A column row names a
    /// school, a speciality (Bartholomew) or "Choose One".
    let private resolveColumn (ctx: DecisionContext) (quality: string) (tableRoll: int) : JsonObject =
        let entry = clanEntry ctx.character
        let education = D5Education.getObject "education" entry
        let clanName = Tables.getString "clan" entry
        let key = if quality = "Standard" then "standard" else "elite"
        let rows =
            match education.[key] with
            | :? JsonArray as arr -> arr
            | _ -> decisionError $"Clan {clanName} has no {quality} School Column"
        let sub = Dice.d6 ctx.rng
        let row = rowFor rows sub
        let school = Tables.getString "school" row
        if school = "Choose One" then
            chooseOne ctx tableRoll
        elif String.IsNullOrEmpty school then
            let block = blockForSpeciality (Tables.getString "speciality" row) quality
            D5Education.newResult (Some quality) (Some tableRoll) (Tables.getString "description" block) block
        else
            D5Education.newResult (Some quality) (Some tableRoll) school (blockFor school quality)

    /// Roll 1d6 on the clan's education table and resolve the cell.
    let private resolveEducation (ctx: DecisionContext) : JsonObject =
        let entry = clanEntry ctx.character
        let education = D5Education.getObject "education" entry
        let roll = Dice.d6 ctx.rng
        let row = rowFor (D5Education.getArray "table" education) roll
        let cell = Tables.getString "education" row
        let cellLower = cell.ToLowerInvariant()
        if cellLower.StartsWith("roll on standard") then
            resolveColumn ctx "Standard" roll
        elif cellLower.StartsWith("roll on elite") then
            resolveColumn ctx "Elite" roll
        elif cell = "Choose One" then
            chooseOne ctx roll
        else
            let clanName = Tables.getString "clan" entry
            D5Education.newResult (Some $"Clan {clanName}") (Some roll) cell (blockFor cell "Standard")

    // ------------------------------------------------------------------
    // The event tables
    // ------------------------------------------------------------------

    let private mergeInto (target: JsonObject) (source: JsonObject) : unit =
        for kvp in source do
            target.[kvp.Key] <- if isNull kvp.Value then null else kvp.Value.DeepClone()

    /// Roll the Imperial adolescent event(s) into a fresh field object. A 2d20
    /// of 13-20 sends the character to the clan's own event table. The mech's
    /// random parts (age years) resolve against this fresh object.
    let private rollEvents (ctx: DecisionContext) : JsonObject =
        let out = JsonObject()
        let roll = Dice.d20 ctx.rng + Dice.d20 ctx.rng
        out.["adolescent_roll"] <- JsonBuild.intNode roll
        let entry = Tables.imperialClan ctx.character.imperial.clan
        let event =
            match entry with
            | Some e when roll >= 13 && roll <= 20 ->
                let clanRoll = Dice.d6 ctx.rng
                let ev = rowFor (D5Education.getArray "adolescent_events" e) clanRoll
                out.["clan_event_roll"] <- JsonBuild.intNode clanRoll
                out.["clan_event"] <- JsonBuild.strNode (Tables.getString "event" ev)
                ev
            | _ ->
                Tables.adolescentEventFor (Character.eventFaction ctx.character) roll
        out.["adolescent_event"] <- JsonBuild.strNode (Tables.getString "event" event)
        out.["adolescent_traits"] <- JsonBuild.strNode (Tables.getString "traits" event)
        out.["adolescent_effects"] <- JsonBuild.strNode (Tables.getString "effects" event)
        match D5Education.tryGetObj "mech" event with
        | Some mech when mech.Count > 0 ->
            out.["adolescent_mech"] <- EventMech.resolveMechRandom ctx.rng mech out
        | _ -> ()
        out

    let private withEventsImperial (ctx: DecisionContext) (resolved: JsonObject) : JsonObject =
        if ctx.character.free then
            // the free method: the adolescent event is picked from the tables
            resolved.["stage"] <- JsonBuild.strNode "event"
            resolved
        else
            mergeInto resolved (rollEvents ctx)
            resolved

    // ------------------------------------------------------------------
    // Rolling, picking and options
    // ------------------------------------------------------------------

    let private roll (ctx: DecisionContext) : JsonObject =
        withEventsImperial ctx (resolveEducation ctx)

    let private pick (ctx: DecisionContext) (optionId: string) : JsonObject =
        let sep = optionId.IndexOf('|')
        let name = if sep < 0 then optionId else optionId.Substring(sep + 1)
        let block = blockFor name "Standard"
        let quality = Tables.getString "quality" block
        let quality = if String.IsNullOrEmpty quality then "Standard" else quality
        let resolved = D5Education.newResult (Some quality) None name block
        resolved.["picked"] <- JsonBuild.boolNode true
        withEventsImperial ctx resolved

    let private options (_: DecisionContext) : OptionItem list =
        let schoolOptions =
            pickableSchools ()
            |> List.map (fun name ->
                let block =
                    rawBlock name
                    |> Option.defaultWith (fun () -> decisionError $"Unknown education: {name}")
                let speciality = Tables.getString "speciality" block
                let quality = Tables.getString "quality" block
                let lp = if quality = "Standard" then 1 else 2
                { id = $"school|{name}"
                  label = $"{name} ({speciality}, {quality})"
                  lp = lp
                  action = "pick"
                  note = None })
        let brotherhoodOptions = [
            { id = "school|Brotherhood Academy"
              label = "Brotherhood Academy (Standard, core book)"
              lp = 1; action = "pick"; note = None }
            { id = "school|Brotherhood Apprenticeship"
              label = "Brotherhood Apprenticeship (Elite, core book)"
              lp = 2; action = "pick"; note = None } ]
        schoolOptions @ brotherhoodOptions

    // ------------------------------------------------------------------
    // Re-rolling the adolescent event
    // ------------------------------------------------------------------

    let private reroll (ctx: DecisionContext) (rerollId: string) : JsonObject =
        if rerollId <> "adolescent" || ctx.state.result.IsNone then
            decisionError "Nothing to re-roll"
        let result = ctx.state.result.Value
        if ctx.character.free then
            // re-open the event pick instead of rolling a new event
            let clone = D5Education.cloneResult result
            clone.["stage"] <- JsonBuild.strNode "event"
            clone
        else
            let clone = D5Education.cloneResult result
            for key in [ "adolescent_mech"; "clan_event_roll"; "clan_event" ] do
                clone.Remove(key) |> ignore
            mergeInto clone (rollEvents ctx)
            clone

    // ------------------------------------------------------------------
    // The free method: the event is picked from the tables. The Imperial
    // table's 13-20 band sends the character to the clan's own table, so both
    // tables are offered: the direct rows as "event|<roll>" and the clan rows
    // as "clan|<roll>".
    // ------------------------------------------------------------------

    let private pendingOptions (ctx: DecisionContext) : OptionItem list =
        let direct =
            Tables.adolescentEventTable (Character.eventFaction ctx.character)
            |> D5Education.tableRows
            |> List.choose (fun row ->
                match row.["roll"] with
                | :? JsonValue as v ->
                    match v.TryGetValue<int>() with
                    | true, roll ->
                        Some { id = $"event|{roll}"
                               label = Tables.getString "event" row
                               lp = 0
                               action = "pick"
                               note = None }
                    | false, _ -> None
                | _ -> None)
        let clan =
            match Tables.imperialClan ctx.character.imperial.clan with
            | None -> []
            | Some entry ->
                match entry.["adolescent_events"] with
                | :? JsonArray as arr ->
                    arr
                    |> D5Education.tableRows
                    |> List.collect (fun row ->
                        let eventText = Tables.getString "event" row
                        let mkOption roll =
                            { id = $"clan|{roll}"
                              label = $"Clan event: {eventText}"
                              lp = 0
                              action = "pick"
                              note = None }
                        match row.["roll"] with
                        | null -> []
                        | :? JsonValue as v ->
                            match v.TryGetValue<int>() with
                            | true, roll -> [ mkOption roll ]
                            | false, _ -> []
                        | :? JsonArray as rolls ->
                            rolls
                            |> Seq.choose (fun item ->
                                match item with
                                | :? JsonValue as rv ->
                                    match rv.TryGetValue<int>() with
                                    | true, roll -> Some roll
                                    | false, _ -> None
                                | _ -> None)
                            |> Seq.map mkOption
                            |> Seq.toList
                        | _ -> [])
                | _ -> []
        direct @ clan

    let private pickPending (ctx: DecisionContext) (optionId: string) : JsonObject =
        let sep = optionId.IndexOf('|')
        let kind = if sep < 0 then optionId else optionId.Substring(0, sep)
        let raw = if sep < 0 then "" else optionId.Substring(sep + 1)
        let isDigits = not (String.IsNullOrEmpty raw) && raw |> Seq.forall Char.IsDigit
        if (kind <> "event" && kind <> "clan") || not isDigits then
            decisionError $"Unknown adolescent event: {optionId}"
        let roll = int raw
        let result =
            ctx.state.result
            |> Option.defaultWith (fun () -> decisionError "Roll or pick a result first.")
        let clone = D5Education.cloneResult result
        for key in [ "adolescent_roll"; "adolescent_event"; "adolescent_traits"
                     "adolescent_effects"; "adolescent_mech"; "clan_event_roll"; "clan_event" ] do
            clone.Remove(key) |> ignore
        let row =
            if kind = "clan" then
                let clanEvents =
                    match Tables.imperialClan ctx.character.imperial.clan with
                    | Some entry ->
                        match entry.["adolescent_events"] with
                        | :? JsonArray as arr -> arr
                        | _ -> JsonArray()
                    | None -> JsonArray()
                let r = rowFor clanEvents roll
                // no 2d20 is rolled in the free method; the first value of the
                // 13-20 band records that the clan table was used
                clone.["adolescent_roll"] <- JsonBuild.intNode 13
                clone.["clan_event_roll"] <- JsonBuild.intNode roll
                clone.["clan_event"] <- JsonBuild.strNode (Tables.getString "event" r)
                r
            else
                let r =
                    Tables.findRow (Tables.adolescentEventTable (Character.eventFaction ctx.character)) roll
                    |> Option.defaultWith (fun () -> decisionError $"No adolescent event for roll {roll}")
                clone.["adolescent_roll"] <- JsonBuild.intNode roll
                r
        clone.["adolescent_event"] <- JsonBuild.strNode (Tables.getString "event" row)
        clone.["adolescent_traits"] <- JsonBuild.strNode (Tables.getString "traits" row)
        clone.["adolescent_effects"] <- JsonBuild.strNode (Tables.getString "effects" row)
        match D5Education.tryGetObj "mech" row with
        | Some mech when mech.Count > 0 ->
            clone.["adolescent_mech"] <- EventMech.resolveMechRandom ctx.rng mech clone
        | _ -> ()
        clone.Remove("stage") |> ignore
        clone

    // ------------------------------------------------------------------
    // Choices and applying
    // ------------------------------------------------------------------

    /// The Imperial talent pool also draws on the elective skills when the
    /// school's talent text names them ("...or Elective Skills").
    let private imperialEligibleSkills (c: Character) (data: JsonObject) : string list =
        let skills = D5Education.eligibleTalentSkills c data
        if (D5Education.talentText data).Contains("Elective") then
            let electives = Tables.getStringList "elective skills" data
            skills @ (electives |> List.filter (fun s -> not (List.contains s skills)))
        else
            skills

    let private imperialChoiceSpecs (c: Character) (result: JsonObject option) : ChoiceSpec list =
        let specs = D5Education.coreChoiceSpecsWith imperialEligibleSkills c result
        match result with
        | Some res when D5Education.jsonTruthy (res.["choose_one"]) ->
            let choiceSpec = {
                Choices.defaultSpec with
                    name = "education_choice"
                    label = "Rolled Choose One: pick your school"
                    kind = ChoiceKind.Select
                    count = Some 1
                    options = Tables.getStringList "options" res }
            choiceSpec :: specs
        | _ -> specs

    /// Apply: a Choose One result first resolves the player's school pick, then
    /// the core apply runs. The specs validate against the recorded result (as
    /// the Python self.choices did); the stat block applies the adjusted result.
    let private apply (c: Character) (input: DecisionInput) : Character =
        let original = input.result
        let result =
            original
            |> Option.defaultWith (fun () -> decisionError "Roll or pick a result first.")
        let input =
            if D5Education.jsonTruthy (result.["choose_one"]) then
                let options = Tables.getStringList "options" result
                let chosenRaw =
                    match Map.tryFind "education_choice" input.choices with
                    | Some (:? JsonValue as v) ->
                        match v.TryGetValue<string>() with
                        | true, s -> s
                        | false, _ -> ""
                    | _ -> ""
                let chosen =
                    if String.IsNullOrEmpty chosenRaw then Tables.getString "name" result
                    else chosenRaw
                if not (List.contains chosen options) then
                    decisionError $"Invalid education: {chosen}"
                let adjusted = D5Education.cloneResult result
                adjusted.["name"] <- JsonBuild.strNode chosen
                adjusted.["data"] <- (blockFor chosen "Standard").DeepClone()
                { input with result = Some adjusted }
            else
                input
        let c = D5Education.applyCore imperialChoiceSpecs original D5Education.title c input
        let finalResult =
            input.result
            |> Option.defaultWith (fun () -> decisionError "Roll or pick a result first.")
        match D5Education.tryGetInt "clan_event_roll" finalResult with
        | Some clanRoll ->
            let clan = c.imperial.clan |> Option.defaultValue "None"
            let adoRoll = Tables.getInt "adolescent_roll" finalResult
            Character.log $"Adolescent event roll {adoRoll} sent you to Clan {clan}'s table (roll {clanRoll})" c
        | None -> c

    /// Decision 5 on the Imperial clan education tables.
    let decision : Decision =
        { Decision.baseDecision "d5" D5Education.title prompt with
            pendingPrompt = D5Education.pendingPrompt
            canRoll = true
            options = Some options
            rerolls = Some D5Education.coreRerolls
            extraActions = Some D5Education.coreExtraActions
            choices = Some (fun ctx -> imperialChoiceSpecs ctx.character ctx.state.result)
            pendingPick = Some D5Education.pendingPickCore
            pendingOptions = Some pendingOptions
            roll = Some roll
            // no rollTarget: the Imperial table offers only pick options
            pick = Some pick
            pickPending = Some pickPending
            reroll = Some reroll
            runExtra = Some D5Education.coreRunExtra
            apply = apply }
