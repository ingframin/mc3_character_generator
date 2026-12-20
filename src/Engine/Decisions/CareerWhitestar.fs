namespace MC3.Engine.Decisions

open System
open System.Text.Json.Nodes
open MC3.Engine

// FS0040: `decision` builds a recursive record so the overrides dispatch
// through `self` (the Python virtual methods). `self` is only read inside the
// deferred closures (pick/apply), which run after construction, so the
// delayed-reference initialization check never triggers.
#nowarn "40"

/// <summary>
/// D6WhitestarCareer: the Whitestar primary-career phase.
/// (Port of career_whitestar.py.)
///
/// Whitestar variant (faction source book): the Whitestar Primary Career Table
/// (columns A-D) with the Organisation, Renewal (Technical), Gathering and
/// Preservation (Military) sub-tables.
///
/// Careers cross boundaries in the Federation, so from the second Career Phase
/// on a character may roll or pick freely; continuing a career for a second
/// subsequent phase, and entering an Iconic Career, each earn one Federation
/// Commendation. Unemployment adds two years instead of 1d6+1, may be replaced
/// by any Column A result or by the Militia, and two d20 decide whether the
/// system catches up with the character. A Criminal Record restricts the table
/// to Columns A and B.
///
/// The Python subclass overrides dispatch through `self`; here the overrides
/// are fields on the Decision value, and the base logic is reused through
/// D6Career's implementations parameterized by this decision (`self`).
/// </summary>
module CareerWhitestar =

    /// The Dark Symmetry Icon face of a d20.
    let DARK_SYMMETRY_ICON = 20

    let MILITIA = "Preservation (Military)"
    let ACCEPT_FIRING = "Accept being fired"
    let BUY_OFF = "Spend a Federation Commendation to avoid being fired"

    // ------------------------------------------------------------------
    // Rolling helpers
    // ------------------------------------------------------------------

    /// Two years, and two d20 decide whether the system catches up. Rolled
    /// here so that apply only replays recorded data. Updates the roll-time
    /// result builder in place.
    let private noteUnemployment (rng: Random) (result: JsonObject) : unit =
        if (CareerTables.tryGetString "career" result) <> Some "Unemployed" then
            ()
        else
            let dice = [ Dice.d20 rng; Dice.d20 rng ]
            result.["age_years"] <- JsonBuild.intNode 2
            let diceArr = JsonArray()
            for d in dice do
                diceArr.Add(JsonBuild.intNode d)
            result.["unemployment_dice"] <- diceArr
            let icons = dice |> List.filter (fun d -> d = DARK_SYMMETRY_ICON) |> List.length
            result.["unemployment_icons"] <- JsonBuild.intNode icons

    /// Column A results or the Militia on the first career phase; the current
    /// career or the Militia afterwards.
    let private unemploymentAlternatives (phase: int) (character: Character) : string list =
        let names = ResizeArray<string>()
        if phase <= 1 then
            for item in CareerTables.careerRows "A" character.faction do
                match item with
                | :? JsonObject as row ->
                    let career = Tables.getString "career" row
                    if not (CareerTables.isMetaRow row)
                       && career <> "Unemployed"
                       && not (names.Contains(career)) then
                        names.Add(career)
                | _ -> ()
        else
            match CareerRules.lastPrimary character [ "Unemployed" ] with
            | Some previous -> names.Add(previous)
            | None -> ()
        if not (names.Contains(MILITIA)) then
            names.Add(MILITIA)
        List.ofSeq names

    /// Whether the Whitestar table carries a career name (Python _in_table).
    let private inTable (name: string) : bool =
        try
            CareerTables.careerRow name (Some "Whitestar") |> ignore
            true
        with
        | :? DecisionException -> false

    // ------------------------------------------------------------------
    // Options
    // ------------------------------------------------------------------

    let private optionsImpl (phase: int) (ctx: DecisionContext) : OptionItem list =
        let character = ctx.character
        let mutable out = D6Career.optionsImpl phase ctx
        if character.whitestar.criminalRecord then
            out <- out |> List.filter (fun o ->
                let col = CareerTables.firstSegment o.id
                col = "A" || col = "B")
            out <- out |> List.map (fun o ->
                let name = CareerTables.lastSegment o.id
                if name = "Criminal" || name = MILITIA then
                    { o with lp = 0; label = o.label + " (free: Criminal Record)" }
                else o)
        if phase >= 2 then
            out <- out |> List.map (fun o -> { o with lp = 0 })
        if character.whitestar.sdvcSkill.IsSome then
            out <- out @ [{ id = $"sdvc|{MILITIA}"
                            label = $"{MILITIA} (free: Stronghold Defence Volunteer Cadre)"
                            lp = 0
                            action = "pick"
                            note = None }]
        out

    // ------------------------------------------------------------------
    // Picking
    // ------------------------------------------------------------------

    let private pickChecked (self: Decision) (phase: int) (ctx: DecisionContext)
        (optionId: string) (name: string) (flags: JsonObject) : JsonObject =
        let valid =
            Decision.getOptions self ctx |> List.map (fun o -> o.id) |> Set.ofList
        if not (Set.contains optionId valid) then
            decisionError "That choice is not available now"
        let result = D6Career.pickNamedImpl phase ctx name flags
        noteUnemployment ctx.rng result
        result

    /// A free career from education: the Whitestar table renames a few core
    /// careers, so a name it does not carry is taken from the core table.
    let private pickFree (self: Decision) (phase: int) (ctx: DecisionContext) (optionId: string) : JsonObject =
        let name = optionId.Substring("free|".Length)
        if inTable name then
            let flags = JsonObject()
            flags.["free"] <- JsonBuild.boolNode true
            pickChecked self phase ctx optionId name flags
        else
            let valid =
                Decision.getOptions self ctx |> List.map (fun o -> o.id) |> Set.ofList
            if not (Set.contains optionId valid) then
                decisionError "That choice is not available now"
            let column, row = CareerTables.careerRow name None
            let resolved = JsonObject()
            resolved.["column"] <- JsonBuild.strNode column
            resolved.["roll"] <-
                row.["roll"] |> Option.ofObj |> Option.map (fun n -> n.DeepClone()) |> Option.toObj
            resolved.["career"] <- JsonBuild.strNode (Tables.getString "career" row)
            resolved.["data"] <- row.DeepClone()
            resolved.["free"] <- JsonBuild.boolNode true
            let result = CareerRolling.withEvents ctx.rng resolved ctx.character
            noteUnemployment ctx.rng result
            result

    let private pickImpl (self: Decision) (phase: int) (ctx: DecisionContext) (optionId: string) : JsonObject =
        if optionId.StartsWith("free|") then
            pickFree self phase ctx optionId
        elif optionId.StartsWith("sdvc|") then
            let name = optionId.Substring("sdvc|".Length)
            let flags = JsonObject()
            flags.["sdvc"] <- JsonBuild.boolNode true
            pickChecked self phase ctx optionId name flags
        else
            let result = D6Career.pickImpl self phase ctx optionId
            noteUnemployment ctx.rng result
            result

    let private rollImpl (phase: int) (ctx: DecisionContext) : JsonObject =
        let result = D6Career.rollImpl phase ctx
        noteUnemployment ctx.rng result
        result

    let private rollTargetImpl (phase: int) (ctx: DecisionContext) (target: string) : JsonObject =
        let result = D6Career.rollTargetImpl phase ctx target
        noteUnemployment ctx.rng result
        result

    // ------------------------------------------------------------------
    // Extra actions: the Whitestar unemployment rule (the result may be ignored)
    // ------------------------------------------------------------------

    let private extraActionsImpl (phase: int) (ctx: DecisionContext) : ExtraActionItem list =
        match ctx.state.result with
        | Some res when (CareerTables.tryGetString "career" res) = Some "Unemployed" ->
            unemploymentAlternatives phase ctx.character
            |> List.map (fun name ->
                { id = $"unemployed|{name}"
                  label = $"Ignore the Unemployed result and enter: {name}"
                  lp = 0 })
        | _ -> []

    let private runExtraImpl (phase: int) (ctx: DecisionContext) (extraId: string) : JsonObject option =
        match ctx.state.result with
        | None -> decisionError "Unknown action"
        | Some _ ->
            if not (extraId.StartsWith("unemployed|")) then
                decisionError "Unknown action"
            let name = CareerTables.afterFirstPipe extraId
            if not (List.contains name (unemploymentAlternatives phase ctx.character)) then
                decisionError "That career is not available now"
            let flags = JsonObject()
            flags.["unemployment_override"] <- JsonBuild.boolNode true
            Some (D6Career.pickNamedImpl phase ctx name flags)

    // ------------------------------------------------------------------
    // Choices
    // ------------------------------------------------------------------

    /// The sub-tables differ in their Elective Skills, so the electives of
    /// every sub-career of the rolled family are offered.
    let private mergeSubElectives (res: JsonObject) (specs: ChoiceSpec list) : ChoiceSpec list =
        let variants =
            CareerTables.tryGetObject "sub_variants" res |> Option.defaultValue (JsonObject())
        let rolled = CareerTables.tryGetString "sub_name" res
        let blocks = ResizeArray<JsonObject>()
        match rolled with
        | Some r ->
            match variants.[r] with
            | :? JsonObject as b -> blocks.Add(b)
            | _ -> ()
        | None -> ()
        for kvp in variants do
            if Some kvp.Key <> rolled then
                match kvp.Value with
                | :? JsonObject as b -> blocks.Add(b)
                | _ -> ()
        let merged = ResizeArray<string>()
        for block in blocks do
            for skill in CareerTables.rowSkills block "elective skills" do
                if not (merged.Contains(skill)) then
                    merged.Add(skill)
        if merged.Count = 0 then
            specs
        else
            specs
            |> List.map (fun s ->
                if s.name = "elective_skills" then { s with options = List.ofSeq merged }
                else s)

    /// A Streltsy may serve as an officer, with the Officer Elective Skills
    /// listed in the career entry.
    let private addOfficerElectives (res: JsonObject) (character: Character) (specs: ChoiceSpec list) : ChoiceSpec list =
        let officerRule =
            CareerTables.tryGetBool "officer_rule" res |> Option.defaultValue false
        if not officerRule then
            specs
        else
            let subName = CareerTables.tryGetString "sub_name" res |> Option.defaultValue ""
            let block =
                match CareerTables.tryGetObject "sub_variants" res with
                | Some variants ->
                    match variants.[subName] with
                    | :? JsonObject as o -> Some o
                    | _ -> None
                | None -> None
            let officer =
                match block with
                | Some b -> Tables.getStringList "officer elective skills" b
                | None -> []
            if List.isEmpty officer then
                specs
            else
                let command = (Character.skill "Command" character).expertise >= 1
                if List.isEmpty character.careers && not command then
                    specs
                else
                    specs
                    |> List.map (fun s ->
                        if s.name = "elective_skills" then
                            let added =
                                officer |> List.filter (fun skill -> not (List.contains skill s.options))
                            { s with options = s.options @ added
                                     label = s.label + " (the Streltsy's Officer Elective Skills are available)" }
                        else s)

    /// The Cadre skill counts as an Elective Skill in every career that does
    /// not already provide it.
    let private addSdvcElective (res: JsonObject) (character: Character) (specs: ChoiceSpec list) : ChoiceSpec list =
        match character.whitestar.sdvcSkill with
        | None -> specs
        | Some skill ->
            let row = CareerTables.getObject "data" res
            let taken =
                CareerTables.rowSkills row "mandatory skills"
                @ CareerTables.rowSkills row "elective skills"
            if List.contains skill taken then
                specs
            else
                specs
                |> List.map (fun s ->
                    if s.name = "elective_skills" && not (List.contains skill s.options) then
                        { s with options = s.options @ [ skill ] }
                    else s)

    let private addCommendationSpec (res: JsonObject) (character: Character) (specs: ChoiceSpec list) : ChoiceSpec list =
        let mech =
            CareerTables.tryGetObject "event_mech" res |> Option.defaultValue (JsonObject())
        if not (CareerTables.flag "commendation_avoidable" mech) then
            specs
        elif character.whitestar.commendations < 1 then
            specs
        else
            let commendationSpec = {
                Choices.defaultSpec with
                    name = "commendation_spend"
                    label = "Accused of a serious crime: you are Fired, unless you spend a Federation Commendation"
                    kind = ChoiceKind.Select
                    count = Some 1
                    options = [ ACCEPT_FIRING; BUY_OFF ]
            }
            specs @ [ commendationSpec ]

    let private choicesImpl (phase: int) (ctx: DecisionContext) : ChoiceSpec list =
        let specs = D6Career.choicesImpl phase ctx
        match ctx.state.result with
        | None -> specs
        | Some res ->
            let specs = mergeSubElectives res specs
            let specs = addOfficerElectives res ctx.character specs
            let specs = addSdvcElective res ctx.character specs
            addCommendationSpec res ctx.character specs

    // ------------------------------------------------------------------
    // Applying
    // ------------------------------------------------------------------

    let private applyUnemployment (phase: int) (character: Character) (result: JsonObject) : Character =
        if (CareerTables.tryGetString "career" result) <> Some "Unemployed" then
            character
        else
            let diceText =
                result.["unemployment_dice"] |> Option.ofObj
                |> Option.map CareerTables.pyNodeText |> Option.defaultValue "None"
            let c1 =
                Character.log $"Unemployed: two years added instead of 1d6+1; the two d20 rolled {diceText}" character
            let icons = CareerTables.tryGetInt "unemployment_icons" result |> Option.defaultValue 0
            if icons > 0 then
                let c2 =
                    { c1 with whitestar = { c1.whitestar with forcedIconic = Some "Nameless or Waste Walker" } }
                Character.log "Dark Symmetry Icons: the system has caught up with you. Your next career choice must be the Nameless or the Waste Walker Iconic Career" c2
            elif phase >= 2 then
                Character.log "You may begin play immediately, though you are tarnished as a freeloader and ostracised by Whitestar society until you redeem yourself" c1
            else
                c1

    let private applyCommendationChoice (character: Character) (result: JsonObject) (choices: ChoiceMap) : Character =
        let mech =
            CareerTables.tryGetObject "event_mech" result |> Option.defaultValue (JsonObject())
        if not (CareerTables.flag "commendation_avoidable" mech) then
            character
        else
            let spend =
                match Map.tryFind "commendation_spend" choices with
                | Some (ChoiceAnswer.Text s) when not (System.String.IsNullOrEmpty s) -> Some s
                | _ -> None
            if spend = Some BUY_OFF && character.whitestar.commendations > 0 then
                let c1 = Character.addCommendations -1 "bought off a criminal accusation" character
                Character.log "Spent a Federation Commendation: you are not fired" c1
            else
                Character.recordFiring (List.tryLast character.careers) character

    let private applyImpl (self: Decision) (phase: int) (c: Character) (input: DecisionInput) : Character =
        let before = List.length c.careers
        let previous = CareerRules.lastPrimary c [ "Unemployed" ]
        let c1 = D6Career.applyImpl self phase c input
        let result =
            input.result |> Option.defaultWith (fun () -> decisionError "Roll or pick a result first.")
        let choices = CareerChoices.choiceMapOf input.choices
        let career =
            if List.length c1.careers > before then List.tryLast c1.careers else None
        let c2 =
            match career, previous with
            | Some car, Some prev when car = prev ->
                let c = Character.addCommendations 1 $"continued {car} for a second subsequent Career Phase" c1
                Character.log $"Continued {car}: gained one Federation Commendation (now {c.whitestar.commendations})" c
            | _ -> c1
        let c3 =
            if CareerTables.flag "sdvc" result then
                let careerText = career |> Option.defaultValue "None"
                Character.log $"Entered the Military Primary Career through the Stronghold Defence Volunteer Cadre: {careerText}" c2
            else
                c2
        let c4 =
            if CareerTables.flag "unemployment_override" result then
                let careerText = career |> Option.defaultValue "None"
                Character.log $"Ignored the Unemployed result: you enter {careerText}" c3
            else
                c3
        let c5 = applyUnemployment phase c4 result
        applyCommendationChoice c5 result choices

    // ------------------------------------------------------------------
    // The Decision value for one Whitestar career phase
    // ------------------------------------------------------------------

    let decision (phase: int) : Decision =
        let baseD = D6Career.decision phase
        let rec self = {
            baseD with
                options = Some (optionsImpl phase)
                roll = Some (rollImpl phase)
                rollTarget = Some (rollTargetImpl phase)
                pick = Some (fun ctx optionId -> pickImpl self phase ctx optionId)
                choices = Some (choicesImpl phase)
                extraActions = Some (extraActionsImpl phase)
                runExtra = Some (fun ctx extraId -> runExtraImpl phase ctx extraId)
                apply = (fun c input -> applyImpl self phase c input)
        }
        self
