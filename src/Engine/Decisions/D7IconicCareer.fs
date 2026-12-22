namespace MC3.Engine.Decisions

open System
open System.Text.Json.Nodes
open MC3.Engine

/// <summary>
/// D7IconicCareer: the Iconic Career step (port of d7_iconic_career.py).
///
/// Iconic Careers have prerequisites and an entry skill test: the difficulty
/// is the number of successes needed on 2d20 against the chosen skill
/// (attribute + expertise; dice within focus generate an extra success). One
/// to three Life points reduce the difficulty by one each, spent before
/// rolling. If you fail the test, you enter a Primary Career instead (the
/// controller routes to D7IconicFail).
///
/// Capabilities: Pickable + PresentsChoices + TakesEntryTest, plus the free
/// method's pending career-event pick. The result is a JsonObject carrying
/// career, data (the DeepClone'd career row), stage ("test" | "event" |
/// "tested"), and — once tested — test (the entry-test record), patron (a
/// Heretic entry) and the pre-resolved career event fields.
///
/// Life-point contract: runTest embeds the new total pending Life points of
/// the step as "lp_spent" in the returned TestResult.detail; the controller
/// sets state.pendingLp from it and, on a failure, routes to iconic_fail using
/// detail's lp_spent / test / career.
/// </summary>
module D7IconicCareer =

    let title = "Iconic Career"

    let prompt =
        "Iconic Careers have prerequisites and an entry skill test: the " +
        "difficulty is the number of successes needed on 2d20 against the " +
        "chosen skill (attribute + expertise; dice within focus generate an " +
        "extra success). One to three Life points reduce the difficulty by " +
        "one each, spent before rolling. If you fail the test, you enter a " +
        "Primary Career instead."

    let pendingPrompt = "Choose a career event"

    // ------------------------------------------------------------------
    // JSON helpers
    // ------------------------------------------------------------------

    /// Python truthiness of a JSON value (null/false/0/""/empty are falsy).
    let private jsonTruthy (node: JsonNode) : bool =
        match node with
        | null -> false
        | :? JsonValue as v ->
            match v.TryGetValue<bool>() with
            | true, b -> b
            | false, _ ->
                match v.TryGetValue<int>() with
                | true, i -> i <> 0
                | false, _ ->
                    match v.TryGetValue<string>() with
                    | true, s -> s <> ""
                    | false, _ -> true
        | :? JsonArray as arr -> arr.Count > 0
        | :? JsonObject as o -> o.Count > 0
        | _ -> false

    let private readIntList (node: JsonNode) : int list =
        match node with
        | :? JsonArray as arr ->
            arr
            |> Seq.choose (fun item ->
                match item with
                | :? JsonValue as v ->
                    match v.TryGetValue<int>() with
                    | true, i -> Some i
                    | false, _ -> None
                | _ -> None)
            |> Seq.toList
        | _ -> []

    let private readStringList (node: JsonNode) : string list =
        match node with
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
        | _ -> []

    /// Merge the fields of one fresh JsonObject into a result builder.
    let private mergeInto (target: JsonObject) (fields: JsonObject) : unit =
        for kvp in fields do
            target.[kvp.Key] <- if isNull kvp.Value then null else kvp.Value.DeepClone()

    /// The bool value of a result field, if present.
    let private resultBool (key: string) (obj: JsonObject) : bool =
        CareerTables.tryGetBool key obj |> Option.defaultValue false

    // ------------------------------------------------------------------
    // Options (Pickable): the eligible iconic careers
    // ------------------------------------------------------------------

    let options (ctx: DecisionContext) : OptionItem list =
        let c = ctx.character
        let factionKey =
            (match c.faction with Some f -> f | None -> "").ToLowerInvariant()
        Tables.iconicCareers ()
        |> List.choose (fun career ->
            let hereticEntry = jsonTruthy career.["heretic_entry"]
            if hereticEntry && Heretic.isHeretic c then
                // a Heretic enters the cult's own Iconic Careers instead
                None
            else
                let basePrereqs = Tables.getStringList "prerequisites" career
                let prereqs =
                    if factionKey <> "" then
                        let factionPrereqs =
                            Tables.getStringList $"{factionKey}_prerequisites" career
                        if List.isEmpty factionPrereqs then basePrereqs else factionPrereqs
                    else basePrereqs
                if not (prereqs |> List.forall (fun p -> Prerequisites.prereqMet c p)) then
                    None
                else
                    let difficulty = Tables.getInt "difficulty" career
                    let difficultyChoice = readIntList career.["difficulty_choice"]
                    let note =
                        if not (List.isEmpty difficultyChoice) then
                            $"Difficulty {List.head difficultyChoice}-{List.last difficultyChoice} (your choice)"
                        else
                            $"Difficulty {difficulty}"
                    let careerName = Tables.getString "career" career
                    if c.free && hereticEntry then
                        // no entry test in the free method, so the patron is
                        // chosen with the career itself
                        Heretic.cults ()
                        |> List.map (fun cult ->
                            let apostle = Tables.getString "apostle" cult
                            { id = $"{careerName}|{apostle}"
                              label = $"{careerName} (patron: {apostle})"
                              lp = 0
                              action = "pick"
                              note = Some note })
                        |> Some
                    else
                        Some [ { id = careerName
                                 label = careerName
                                 lp = 0
                                 action = "pick"
                                 note = Some note } ])
        |> List.concat

    // ------------------------------------------------------------------
    // Pick (Pickable): build the initial result
    // ------------------------------------------------------------------

    let pick (ctx: DecisionContext) (optionId: string) : JsonObject =
        let c = ctx.character
        let sep = optionId.IndexOf('|')
        let careerName = if sep < 0 then optionId else optionId.Substring(0, sep)
        let patron = if sep < 0 then "" else optionId.Substring(sep + 1)
        let career =
            Tables.iconicCareers ()
            |> List.tryFind (fun x -> Tables.getString "career" x = careerName)
            |> Option.defaultWith (fun () -> decisionError $"Unknown iconic career: {optionId}")
        let hereticEntry = jsonTruthy career.["heretic_entry"]
        if hereticEntry && Heretic.isHeretic c then
            decisionError "Already a Heretic; enter the cult's own Iconic Careers instead"
        let result = JsonObject()
        result.["career"] <- JsonBuild.strNode (Tables.getString "career" career)
        result.["data"] <- career.DeepClone()
        if c.free then
            // the free method bypasses the entry test: the career is granted
            // once its prerequisites are met, and its career event is picked
            // from the table next. With no test, the highest offered difficulty
            // is the rational choice (it grants the most Gifts/talents).
            if hereticEntry then
                if Heretic.cultOf (Some patron) |> Option.isNone then
                    decisionError $"Unknown Dark Apostle: {patron}"
            elif patron <> "" then
                decisionError $"Unknown iconic career: {optionId}"
            result.["stage"] <- JsonBuild.strNode "event"
            result.["age_years"] <- JsonBuild.intNode (Dice.d6 ctx.rng + 1)
            let difficultyChoice = readIntList career.["difficulty_choice"]
            let freeDifficulty =
                let baseDiff = Tables.getInt "difficulty" career
                let candidates = if List.isEmpty difficultyChoice then [ baseDiff ] else difficultyChoice
                List.max candidates
            result.["free_difficulty"] <- JsonBuild.intNode freeDifficulty
            if hereticEntry then
                result.["patron"] <- JsonBuild.strNode patron
            result
        else
            if patron <> "" then
                decisionError $"Unknown iconic career: {optionId}"
            result.["stage"] <- JsonBuild.strNode "test"
            result

    // ------------------------------------------------------------------
    // The free method: no entry test, the career event is picked
    // ------------------------------------------------------------------

    let pendingPick (ctx: DecisionContext) : bool =
        ctx.character.free
        && (match ctx.state.result with
            | Some result -> Tables.getString "stage" result = "event"
            | None -> false)

    let pendingOptions (ctx: DecisionContext) : OptionItem list =
        CareerRolling.careerEventOptions ctx.character

    let pickPending (ctx: DecisionContext) (optionId: string) : JsonObject =
        let result =
            ctx.state.result
            |> Option.defaultWith (fun () -> decisionError "Roll or pick a result first.")
        CareerRolling.pickCareerEvent ctx.rng result ctx.character optionId

    let rerolls (ctx: DecisionContext) : RerollItem list =
        if ctx.character.free && ctx.state.result.IsSome && not (pendingPick ctx) then
            [ { id = "event"; label = "Choose a different career event"; lp = 0 } ]
        else []

    let reroll (ctx: DecisionContext) (rerollId: string) : JsonObject =
        if ctx.character.free && rerollId = "event" && ctx.state.result.IsSome then
            // re-open the event pick instead of rolling a new event
            let updated = ctx.state.result.Value.DeepClone() :?> JsonObject
            updated.["stage"] <- JsonBuild.strNode "event"
            updated
        else
            decisionError "Nothing to re-roll"

    // ------------------------------------------------------------------
    // The difficulty that grants Gifts/talents
    // ------------------------------------------------------------------

    /// Recorded in the test, or at pick time in the free method (which
    /// bypasses the test).
    let private baseDifficulty (result: JsonObject) : int =
        match CareerTables.tryGetInt "free_difficulty" result with
        | Some d when d <> 0 -> d
        | _ ->
            match CareerTables.tryGetObject "test" result with
            | Some test -> CareerTables.tryGetInt "base_difficulty" test |> Option.defaultValue 1
            | None -> 1

    // ------------------------------------------------------------------
    // Choices (PresentsChoices)
    // ------------------------------------------------------------------

    /// The entry-test form specs (stage = "test").
    let private testStageSpecs (ctx: DecisionContext) (result: JsonObject) : ChoiceSpec list =
        let c = ctx.character
        let data = CareerTables.getObject "data" result
        let specs = ResizeArray<ChoiceSpec>()
        let mandatorySkills = Tables.getStringList "mandatory skills" data
        specs.Add({
            Choices.defaultSpec with
                name = "test_skill"
                label = "Skill for the entry test"
                kind = ChoiceKind.Select
                count = Some 1
                options = mandatorySkills })
        let difficultyChoice = readIntList data.["difficulty_choice"]
        if not (List.isEmpty difficultyChoice) then
            specs.Add({
                Choices.defaultSpec with
                    name = "difficulty_choice"
                    label = "Difficulty (player's choice)"
                    kind = ChoiceKind.Select
                    count = Some 1
                    options = difficultyChoice |> List.map string })
        let highest =
            let d = Tables.getInt "difficulty" data
            if List.isEmpty difficultyChoice then d else List.max difficultyChoice
        let lpAvailable = c.lifePoints - ctx.state.pendingLp
        specs.Add({
            Choices.defaultSpec with
                name = "lp_reduce"
                label = $"Life points to reduce the difficulty (you have {lpAvailable})"
                kind = ChoiceKind.Number
                count = Some 1
                minValue = Some 0
                maxValue = Some (min 3 (min lpAvailable (highest - 1))) })
        if c.faction = Some "Bauhaus" && c.bauhaus.promotions > 0 then
            let promotions = c.bauhaus.promotions
            specs.Add({
                Choices.defaultSpec with
                    name = "promotions_spent"
                    label = $"Promotions to add extra test dice (you have {promotions})"
                    kind = ChoiceKind.Number
                    count = Some 1
                    minValue = Some 0
                    maxValue = Some promotions })
        if jsonTruthy data.["heretic_entry"] then
            // the core book's Heretic career: the patron Apostle is chosen on
            // entering and determines the available Gifts
            let apostles = Heretic.cults () |> List.map (fun cult -> Tables.getString "apostle" cult)
            specs.Add({
                Choices.defaultSpec with
                    name = "patron"
                    label = "Patron Apostle (determines your Dark Gifts and Bleed effects)"
                    kind = ChoiceKind.Select
                    count = Some 1
                    options = apostles })
        List.ofSeq specs

    /// The post-test form specs (also used by apply to validate the answers).
    let private choicesAfterTestFor (c: Character) (result: JsonObject) : ChoiceSpec list =
        let testPassed =
            match CareerTables.tryGetObject "test" result with
            | Some test -> resultBool "passed" test
            | None -> false
        if not c.free && not testPassed then []
        else
            let data = CareerTables.getObject "data" result
            let specs = ResizeArray<ChoiceSpec>()
            let hereticEntry = jsonTruthy data.["heretic_entry"]
            let patron = CareerTables.tryGetString "patron" result
            // elective skills (2 ranks each): choose two
            let mutable elective = {
                Choices.defaultSpec with
                    name = "elective_skills"
                    label = "Elective skills (2 ranks each): choose two"
                    kind = ChoiceKind.Multi
                    count = Some 2
                    options = Tables.getStringList "elective skills" data }
            if hereticEntry && patron.IsSome then
                // the new Heretic keeps the cult's extra Elective option
                match Heretic.cultOf patron with
                | Some cult -> elective <- Heretic.widen elective cult
                | None -> ()
            specs.Add(elective)
            if hereticEntry then
                // the core book's Heretic career (p. 58): Dark Gifts instead of
                // talents, as many as the chosen difficulty
                let nGifts = baseDifficulty result
                let patronText = patron |> Option.defaultValue "None"
                specs.Add({
                    Choices.defaultSpec with
                        name = "iconic_gifts"
                        label =
                            $"Dark Gifts instead of talents — from the Dark Symmetry or {patronText}'s Pattern (choose {nGifts})"
                        kind = ChoiceKind.Multi
                        count = Some nGifts
                        options = Tables.darkGifts () @ Tables.darkGiftPattern patron })
            else
                let talentText = Talents.asText data.["talents"]
                let mutable awardSkills =
                    Tables.skillNames
                    |> Set.toList
                    |> List.sort
                    |> List.filter (fun s -> talentText.Contains(s))
                if List.isEmpty awardSkills then
                    awardSkills <-
                        Tables.getStringList "mandatory skills" data
                        @ Tables.getStringList "elective skills" data
                let mutable eligible = Choices.talentsFor c awardSkills
                if Brotherhood.careerLocksAspect data then
                    // the Aspect is chosen in this same form; its talents become
                    // available from the next step onward
                    let aspectNames = Set.ofList (Talents.allAspectTalentNames ())
                    eligible <- eligible |> List.filter (fun t -> not (Set.contains t aspectNames))
                let mutable nAwards = Talents.talentAwards data.["talents"]
                if jsonTruthy data.["talents_from_difficulty"] then
                    nAwards <- baseDifficulty result
                if nAwards > 0 && not (List.isEmpty eligible) then
                    specs.Add({
                        Choices.defaultSpec with
                            name = "talents"
                            label = "Select talents"
                            kind = ChoiceKind.Multi
                            count = Some (min nAwards (List.length eligible))
                            options = eligible })
            // a cult Iconic Career grants a Dark Gift of its Apostle's Pattern
            match CareerTables.tryGetString "granted_dark_gift_pattern" data with
            | Some apostle when Heretic.isHeretic c ->
                specs.Add({
                    Choices.defaultSpec with
                        name = "pattern_gift"
                        label = $"Dark Gift from the Pattern of {apostle}"
                        kind = ChoiceKind.Select
                        count = Some 1
                        options = Tables.darkGiftPattern (Some apostle) })
            | _ -> ()
            if jsonTruthy data.["may_study_art"] then
                specs.Add({
                    Choices.defaultSpec with
                        name = "study_art"
                        label = "Study the Art: exchange one career talent for Mystic (+2 years to this career)"
                        kind = ChoiceKind.Select
                        count = Some 1
                        options = [ "no"; "yes" ] })
            if Brotherhood.careerLocksAspect data then
                // a Mortificator or Inquisitor must pick a single Aspect now
                specs.Add({
                    Choices.defaultSpec with
                        name = "art_aspect"
                        label = "Aspect of the Art (locked to this one from now on)"
                        kind = ChoiceKind.Select
                        count = Some 1
                        options = Tables.aspectNames () })
            // no Signature Skill benefit on the 3rd/4th career (core p. 50,
            // clarified by the errata on p. 57), as for Primary Careers
            if List.length c.careers < 2
               && List.length (Character.signatureSkills c) < Character.MAX_SIGNATURE_SKILLS then
                let sigOptions =
                    Tables.getStringList "signature skill" data
                    |> List.filter (fun s ->
                        let skill = Character.skill s c
                        skill.expertise >= 1 && not skill.signature)
                if not (List.isEmpty sigOptions) then
                    specs.Add({
                        Choices.defaultSpec with
                            name = "signature_skill"
                            label = "Signature Skill (gains two further ranks)"
                            kind = ChoiceKind.Select
                            count = Some 1
                            options = sigOptions })
            List.ofSeq specs

    /// The choice specs for the current result.
    let choices (ctx: DecisionContext) : ChoiceSpec list =
        match ctx.state.result with
        | None -> []
        | Some result ->
            if pendingPick ctx then
                // the career event is being picked; the form follows it
                []
            elif Tables.getString "stage" result = "test" then
                testStageSpecs ctx result
            else
                choicesAfterTestFor ctx.character result

    // ------------------------------------------------------------------
    // The entry test (TakesEntryTest)
    // ------------------------------------------------------------------

    let private chosenDifficulty (data: JsonObject) (choices: Map<string, JsonNode>) : int =
        let baseDiff = Tables.getInt "difficulty" data
        let difficultyChoice = readIntList data.["difficulty_choice"]
        if List.isEmpty difficultyChoice then baseDiff
        else
            let raw =
                match Map.tryFind "difficulty_choice" choices with
                | Some (:? JsonValue as v) ->
                    match v.TryGetValue<string>() with
                    | true, s -> s
                    | false, _ ->
                        match v.TryGetValue<int>() with
                        | true, i -> string i
                        | false, _ -> ""
                | _ -> ""
            if raw = "" then decisionError "Missing choice: difficulty_choice"
            let parsed =
                match Int32.TryParse raw with
                | true, n -> n
                | false, _ -> decisionError $"Invalid difficulty: {raw}"
            if not (List.contains parsed difficultyChoice) then
                decisionError $"Invalid difficulty: {raw}"
            parsed

    /// Life points reduce the difficulty by one each (at most three).
    let private lifePointsSpent (ctx: DecisionContext) (baseDifficulty: int)
                                 (choices: Map<string, JsonNode>) : int =
        let requested =
            match Map.tryFind "lp_reduce" choices with
            | Some (:? JsonValue as v) ->
                match v.TryGetValue<int>() with
                | true, i -> i
                | false, _ ->
                    match v.TryGetValue<string>() with
                    | true, s -> (match Int32.TryParse s with true, n -> n | false, _ -> 0)
                    | false, _ -> 0
            | _ -> 0
        let lpAvailable = ctx.character.lifePoints - ctx.state.pendingLp
        max 0 (min requested (min 3 (min (baseDifficulty - 1) lpAvailable)))

    /// Bauhaus Promotions buy extra entry-test dice, one each.
    let private promotionsSpent (c: Character) (choices: Map<string, JsonNode>) : int =
        if c.faction <> Some "Bauhaus" then 0
        else
            let requested =
                match Map.tryFind "promotions_spent" choices with
                | Some (:? JsonValue as v) ->
                    match v.TryGetValue<int>() with
                    | true, i -> i
                    | false, _ ->
                        match v.TryGetValue<string>() with
                        | true, s -> (match Int32.TryParse s with true, n -> n | false, _ -> 0)
                        | false, _ -> 0
                | _ -> 0
            max 0 (min requested c.bauhaus.promotions)

    /// Roll the entry test: 2d20 against attribute + expertise, extra dice for
    /// Bauhaus Promotions; the difficulty is reduced by Life points. Returns
    /// the test record as a JsonObject.
    let private rollTest (ctx: DecisionContext) (skill: string) (baseDifficulty: int)
                          (lpReduce: int) (promotionsSpent: int) : JsonObject =
        let c = ctx.character
        let skillObj = Character.skill skill c
        let attribute =
            Tables.skills ()
            |> Seq.tryPick (fun item ->
                match item with
                | :? JsonObject as s when Tables.getString "skill" s = skill ->
                    Some (Tables.getString "attribute" s)
                | _ -> None)
            |> Option.defaultWith (fun () -> decisionError $"Unknown skill: {skill}")
        let tn = Character.attr attribute c + skillObj.expertise
        let difficulty = max 0 (baseDifficulty - lpReduce)
        let dice =
            [ Dice.d20 ctx.rng; Dice.d20 ctx.rng ]
            @ [ for _ in 1 .. promotionsSpent -> Dice.d20 ctx.rng ]
        let successes =
            (dice |> List.sumBy (fun d -> if d <= tn then 1 else 0))
            + (dice |> List.sumBy (fun d -> if skillObj.focus <> 0 && d <= skillObj.focus then 1 else 0))
        let test = JsonObject()
        test.["skill"] <- JsonBuild.strNode skill
        test.["attribute"] <- JsonBuild.strNode attribute
        test.["lp_reduce"] <- JsonBuild.intNode lpReduce
        test.["tn"] <- JsonBuild.intNode tn
        test.["difficulty"] <- JsonBuild.intNode difficulty
        test.["base_difficulty"] <- JsonBuild.intNode baseDifficulty
        test.["promotions_spent"] <- JsonBuild.intNode promotionsSpent
        let diceArr = JsonArray()
        dice |> List.iter (fun d -> diceArr.Add(JsonBuild.intNode d))
        test.["dice"] <- diceArr
        test.["successes"] <- JsonBuild.intNode successes
        test.["passed"] <- JsonBuild.boolNode (successes >= difficulty)
        test

    /// The career event of a passed entry test (pre-resolved for replay).
    /// Rolled through the shared builder so the no-repeat rule applies.
    let private rollCareerEvent (ctx: DecisionContext) (result: JsonObject) : unit =
        result.["age_years"] <- JsonBuild.intNode (Dice.d6 ctx.rng + 1)
        mergeInto result (CareerRolling.rollEvent ctx.rng ctx.character result None true)

    /// Take the entry test. Returns the TestResult whose detail is the full
    /// updated result (with "lp_spent" embedded for the controller).
    let runTest (ctx: DecisionContext) (choices: Map<string, JsonNode>) : TestResult =
        let c = ctx.character
        if c.free then
            decisionError "The free method grants iconic careers without an entry test."
        let result =
            ctx.state.result
            |> Option.defaultWith (fun () -> decisionError "Nothing to test")
        if Tables.getString "stage" result <> "test" then
            decisionError "Nothing to test"
        let data = CareerTables.getObject "data" result
        let choiceMap = CareerChoices.choiceMapOf choices
        // work on a fresh copy so the recorded state is never mutated in place
        let working = result.DeepClone() :?> JsonObject
        let mandatorySkills = Tables.getStringList "mandatory skills" data
        let skill =
            match Choices.choiceValue choiceMap "test_skill" (Some { Choices.defaultSpec with options = mandatorySkills }) with
            | ChoiceAnswer.Text s -> s
            | _ -> decisionError "Invalid choice for test_skill"
        if jsonTruthy data.["heretic_entry"] then
            // recorded in the result so the post-test Gift menu and the replay
            // both know the patron
            let apostles = Heretic.cults () |> List.map (fun cult -> Tables.getString "apostle" cult)
            let patron =
                match Choices.choiceValue choiceMap "patron" (Some { Choices.defaultSpec with options = apostles }) with
                | ChoiceAnswer.Text s -> s
                | _ -> decisionError "Invalid choice for patron"
            working.["patron"] <- JsonBuild.strNode patron
        let baseDiff = chosenDifficulty data choices
        let lpReduce = lifePointsSpent ctx baseDiff choices
        let newPendingLp = ctx.state.pendingLp + lpReduce
        let promotions = promotionsSpent c choices
        let test = rollTest ctx skill baseDiff lpReduce promotions
        working.["stage"] <- JsonBuild.strNode "tested"
        working.["test"] <- test
        let passed = resultBool "passed" test
        if passed then
            rollCareerEvent ctx working
        // embed the new total pending LP for the controller (see module docs)
        working.["lp_spent"] <- JsonBuild.intNode newPendingLp
        { passed = passed; detail = working }

    // ------------------------------------------------------------------
    // Applying: a pure function of the recorded input
    // ------------------------------------------------------------------

    /// What the entry itself cost: Promotions and extra Bauhaus kit.
    let private applyEntryCosts (c: Character) (career: JsonObject) (result: JsonObject) : Character =
        let promotionsSpent =
            match CareerTables.tryGetObject "test" result with
            | Some test -> CareerTables.tryGetInt "promotions_spent" test |> Option.defaultValue 0
            | None -> 0
        let c =
            if c.faction = Some "Bauhaus" && promotionsSpent <> 0 then
                let newPromotions = c.bauhaus.promotions - promotionsSpent
                let c = { c with bauhaus = { c.bauhaus with promotions = newPromotions } }
                Character.log $"Spent {promotionsSpent} Promotion(s) on extra entry-test dice (now {newPromotions})" c
            else c
        if c.faction = Some "Bauhaus" then
            let extraEquipment = Tables.getStringList "bauhaus_extra_equipment" career
            if not (List.isEmpty extraEquipment) then
                let c = (c, extraEquipment) ||> List.fold (fun c item -> Character.addEquipment item c)
                let careerName = Tables.getString "career" career
                let equipmentText = String.concat ", " extraEquipment
                Character.log $"{careerName}: extra equipment — {equipmentText}" c
            else c
        else c

    let private applyTalents (c: Character) (career: JsonObject) (choices: ChoiceMap)
                             (specs: Map<string, ChoiceSpec>) : Character =
        let careerName = Tables.getString "career" career
        let mayStudyArt = jsonTruthy career.["may_study_art"]
        let studyArt =
            match Map.tryFind "study_art" choices with
            | Some (ChoiceAnswer.Text "yes") -> true
            | _ -> false
        let c =
            match Map.tryFind "talents" specs with
            | Some talentSpec ->
                let mutable awards = Choices.multiValues choices talentSpec true
                if mayStudyArt && studyArt then
                    // one talent exchanged for the Mystic talent
                    awards <- if List.isEmpty awards then [] else List.take (List.length awards - 1) awards
                (c, awards) ||> List.fold (fun c talent -> Talents.gain c talent)
            | None ->
                if Talents.talentAwards career.["talents"] = 0 && not (jsonTruthy career.["heretic_entry"]) then
                    let talentsText = Talents.asText career.["talents"]
                    Character.log $"{careerName}: {talentsText} (GM adjudicated)" c
                else c
        let c =
            if mayStudyArt && studyArt then
                let c = Talents.gain c "Mystic"
                let c = { c with age = c.age + 2 }
                Character.log $"{careerName}: studied the Art — Mystic talent gained, +2 years in this career" c
            else c
        let c =
            match CareerTables.tryGetString "granted_talent" career with
            | Some talent -> Talents.gain c talent
            | None -> c
        match Map.tryFind "signature_skill" specs with
        | Some sigSpec ->
            let skill =
                match Choices.choiceValue choices "signature_skill" (Some sigSpec) with
                | ChoiceAnswer.Text s -> s
                | _ -> decisionError "Invalid choice for signature_skill"
            // Python: character.skill(skill).signature = True; train_skill(skill, 2)
            let current = Character.skill skill c
            let c = { c with skills = Map.add skill { current with signature = true } c.skills }
            let _, c' = Character.trainSkill skill 2 "E" c
            c'
        | None -> c

    /// Two ranks in each mandatory skill and in the two electives.
    let private applyTraining (c: Character) (career: JsonObject) (choices: ChoiceMap)
                              (specs: Map<string, ChoiceSpec>) : Character =
        let train2 (c: Character) (skill: string) : Character =
            let _, c' = Character.trainSkill skill 2 "E" c
            c'
        let c = (c, Tables.getStringList "mandatory skills" career) ||> List.fold train2
        let electiveSpec =
            Map.tryFind "elective_skills" specs
            |> Option.defaultWith (fun () -> decisionError "Missing elective_skills spec")
        let electives = Choices.multiValues choices electiveSpec true
        let c = (c, electives) ||> List.fold train2
        applyTalents c career choices specs

    /// Equipment, Earnings Rating, Fame and record effects.
    let private applyBenefits (c: Character) (career: JsonObject) : Character =
        let equipment =
            match career.["equipment"] with
            | :? JsonArray as arr -> readStringList arr
            | :? JsonValue as v ->
                match v.TryGetValue<string>() with
                | true, s -> [ s ]
                | false, _ -> []
            | _ -> []
        let c = (c, equipment) ||> List.fold (fun c item -> Character.addEquipment item c)
        let c =
            match career.["earnings"] with
            | null -> c
            | :? JsonValue as v ->
                match v.TryGetValue<int>() with
                | true, e -> Character.earningsFloor e c
                | false, _ -> c
            | _ -> c
        let c =
            match career.["earnings_cap"] with
            | null -> c
            | :? JsonValue as v ->
                match v.TryGetValue<int>() with
                | true, cap -> Character.capEarnings cap c
                | false, _ -> c
            | _ -> c
        let c =
            let fame = Tables.getInt "fame" career
            if fame <> 0 then Character.addFame fame c else c
        let c =
            if jsonTruthy career.["expunge_criminal_record"] then Character.expungeCriminalRecord c
            else c
        let c =
            if c.faction = Some "Whitestar" then
                // moving into an Iconic Career earns one Federation Commendation
                let careerName = Tables.getString "career" career
                Character.addCommendations 1 $"moved into the Iconic Career {careerName}" c
            else c
        let soak = Tables.getInt "corruption_soak" career
        if soak <> 0 then
            let c =
                { c with capitol =
                            { c.capitol with corruptionSoakDelta = c.capitol.corruptionSoakDelta + soak } }
            let sign = if soak >= 0 then "+" else ""
            Character.log $"Corruption Soak {sign}{soak}" c
        else c

    let private applyCareerRecord (c: Character) (career: JsonObject) (result: JsonObject) : Character =
        let careerName = Tables.getString "career" career
        let c = { c with iconicCareer = Some careerName }
        let c =
            match CareerTables.tryGetString "affiliation" career with
            | Some aff when aff <> "" -> Character.adoptAffiliation aff c
            | _ -> c
        let c = { c with careers = c.careers @ [ careerName ] }
        let c =
            match CareerTables.tryGetInt "age_override" career with
            | Some ageOverride when ageOverride <> 0 ->
                let ageYears = Tables.getInt "age_years" result
                let c = { c with age = c.age + ageOverride }
                Character.log $"{careerName}: age increases by {ageOverride} years instead of {ageYears}" c
            | _ ->
                let ageYears = Tables.getInt "age_years" result
                { c with age = c.age + ageYears }
        let c =
            match CareerTables.tryGetString "special" career with
            | Some special when special <> "" -> Character.log $"{careerName}: {special}" c
            | _ -> c
        let c =
            match CareerTables.tryGetObject "test" result with
            | Some test when test.Count > 0 ->
                let skill = Tables.getString "skill" test
                let tn = Tables.getInt "tn" test
                let difficulty = Tables.getInt "difficulty" test
                let dice = CareerTables.pyNodeText test.["dice"]
                let successes = Tables.getInt "successes" test
                Character.log
                    $"Iconic career: {careerName} (entry test: {skill} TN {tn} vs D{difficulty}, rolled {dice}, {successes} successes)"
                    c
            | _ ->
                // the free method bypasses the entry test
                Character.log $"Iconic career: {careerName} (free method: no entry test)" c
        let eventRoll = Tables.getInt "event_roll" result
        let eventText = Tables.getString "event" result
        let eventEffects = Tables.getString "event_effects" result
        let c = Character.log $"Career event ({eventRoll}): {eventText}. {eventEffects}" c
        Character.recordCareerEvent eventText c

    let private applyEvent (c: Character) (career: JsonObject) (result: JsonObject) : Character =
        let c = EventMech.applyPersecution c result "persecution_roll"
        let mech =
            match result.["event_mech"] with
            | :? JsonObject as m -> m
            | _ -> JsonObject()
        let c = EventMech.applyEventMech c mech
        let c =
            if jsonTruthy career.["persecuted"] then
                let careerName = Tables.getString "career" career
                Character.addPersecution $"The iconic career '{careerName}' is persecuted" c
            else c
        let c =
            match CareerTables.tryGetString "school" career with
            | Some school when school <> "" ->
                { c with mishima = { c.mishima with martialArtsSchool = Some school } }
            | _ -> c
        Heretic.iconicOverlay c career result

    /// Apply the recorded result and the player's choices, once. Pure.
    let apply (c: Character) (input: DecisionInput) : Character =
        let c = Character.spendLp input.lpSpent title c
        let result =
            input.result
            |> Option.defaultWith (fun () -> decisionError "Roll or pick a result first.")
        let choices = CareerChoices.choiceMapOf input.choices
        let testPassed =
            match CareerTables.tryGetObject "test" result with
            | Some test -> resultBool "passed" test
            | None -> false
        if not c.free && not testPassed then
            decisionError "Entry test not passed"
        let career = CareerTables.getObject "data" result
        // the specs are computed before any training, as the Python original did
        let specs =
            choicesAfterTestFor c result
            |> List.map (fun s -> s.name, s)
            |> Map.ofList
        let c = applyEntryCosts c career result
        let c = applyTraining c career choices specs
        let c =
            if jsonTruthy career.["heretic_entry"] then
                // the core book's Heretic career converts the character and
                // grants Dark Gifts instead of talents (p. 58)
                let giftsSpec =
                    Map.tryFind "iconic_gifts" specs
                    |> Option.defaultWith (fun () -> decisionError "Missing iconic_gifts spec")
                let gifts = Choices.multiValues choices giftsSpec true
                Heretic.enterIconic c (CareerTables.tryGetString "patron" result) gifts
            else c
        let c =
            match CareerTables.tryGetString "granted_dark_gift_pattern" career with
            | Some apostle when Heretic.isHeretic c ->
                let giftSpec =
                    Map.tryFind "pattern_gift" specs
                    |> Option.defaultWith (fun () -> decisionError "Missing pattern_gift spec")
                let gift =
                    match Choices.choiceValue choices "pattern_gift" (Some giftSpec) with
                    | ChoiceAnswer.Text g -> g
                    | _ -> decisionError "Invalid choice for pattern_gift"
                let c = Character.gainGift (Some gift) c
                let careerName = Tables.getString "career" career
                Character.log $"{careerName}: Dark Gift from the Pattern of {apostle} — {gift}" c
            | _ -> c
        let c = applyBenefits c career
        let c = applyCareerRecord c career result
        let c = applyEvent c career result
        let c = Brotherhood.noteIconicCareer c career
        Brotherhood.applyAspectChoice c choices (Map.tryFind "art_aspect" specs)

    // ------------------------------------------------------------------
    // The Decision value
    // ------------------------------------------------------------------

    let decision : Decision =
        { Decision.baseDecision "iconic" title prompt with
            pendingPrompt = pendingPrompt
            options = Some options
            choices = Some choices
            pendingPick = Some pendingPick
            pendingOptions = Some pendingOptions
            pick = Some pick
            pickPending = Some pickPending
            rerolls = Some rerolls
            reroll = Some reroll
            runTest = Some runTest
            apply = apply }
