namespace MC3.Engine.Decisions

open System
open System.Text.Json.Nodes
open MC3.Engine

/// <summary>
/// The Brotherhood organisation rules: joining, the Book of Law and the Art.
/// (Port of brotherhood.py.)
///
/// The Brotherhood is not a birth faction. A character joins it as an
/// Apprentice (replacing his education result) or at the start of any career
/// phase; from then on the Book of Law replaces the Citizen talent and the
/// Brotherhood event tables are rolled.
///
/// The career and education steps reach these rules through the late-bound
/// hooks in CareerHooks (CareerRules.fs) and D5Education.fs, which this module
/// registers from the top-level 'do' bindings at the bottom (the same pattern
/// as EventMech.registerHereticPromote). Decision 7 and Decision 8 reference
/// the Art functions (careerLocksAspect, noteIconicCareer, artTalentOption,
/// refuseAssets, aspectChoiceSpec, applyAspectChoice) directly, so this module
/// is compiled before them.
///
/// Every rule is a pure Character -&gt; Character transformation; the joining
/// itself is `join`. Nothing here mutates.
/// </summary>
module Brotherhood =

    /// The affiliation a character takes on joining (see Character.eventFaction).
    let JOIN = "Brotherhood"
    /// The education result that makes a character an Apprentice.
    let APPRENTICESHIP = "Brotherhood Apprenticeship"
    /// A Cybertronic heritage may never join (book rule).
    let REFUSED_HERITAGE = "Cybertronic"
    /// The talents the Book of Law replaces.
    let REPLACED_TALENTS = [ "Under the radar" ]

    let JOIN_APPRENTICE = "join_brotherhood"
    let JOIN_CAREER = "join_brotherhood_career"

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

    // ------------------------------------------------------------------
    // The joining rules themselves
    // ------------------------------------------------------------------

    /// Whether the chapter lets this heritage join at all.
    let mayJoin (c: Character) : bool =
        c.heritage <> Some REFUSED_HERITAGE && c.faction <> Some REFUSED_HERITAGE

    /// Whether a joining may still be offered: no membership yet, and a
    /// heritage the chapter accepts.
    let canJoin (c: Character) : bool =
        (match c.affiliation with
         | None -> true
         | Some a -> String.IsNullOrEmpty a)
        && mayJoin c

    /// The chapter's joining rules: Book of Law, the Brother talent, the vow of
    /// poverty and the Corruption Soak of three. Pure: returns a new Character.
    let join (rank: string) (c: Character) : Character =
        if c.brotherhood.rank.IsSome then c
        elif not (mayJoin c) then
            Character.log $"{JOIN}: a Cybertronic heritage cannot join" c
        else
            let replaced =
                c.talents
                |> List.filter (fun t ->
                    t.StartsWith("Citizen") || List.contains t REPLACED_TALENTS)
            let c =
                { c with talents = c.talents |> List.filter (fun t -> not (List.contains t replaced)) }
            let c = Talents.gain c "Book of Law"
            let c = Talents.gain c "Brother"
            // Python sets character.affiliation directly here (no separate
            // 'Affiliation:' log line); the joining log below covers it.
            let c = { c with affiliation = Some JOIN }
            let c = { c with brotherhood = { c.brotherhood with rank = Some rank } }
            let c = Character.takeVow "Vow of Poverty" c
            let c =
                { c with brotherhood =
                            { c.brotherhood with artTrained = List.contains "Mystic" c.talents } }
            let c =
                { c with capitol =
                            { c.capitol with corruptionSoakDelta = c.capitol.corruptionSoakDelta + 1 } }
            let donated = List.length c.assetNotes
            let c = { c with assetNotes = []; earningsRating = 0 }
            let replacedText =
                if List.isEmpty replaced then "no talent" else String.concat ", " replaced
            let c =
                Character.log
                    $"Joined the Brotherhood as {rank}: the Book of Law and the Brother talents replace {replacedText}; Corruption Soak 3"
                    c
            Character.log
                $"Vow of poverty: the Earnings Rating and {donated} asset(s) are donated to the Brotherhood; equipment may be petitioned for free"
                c

    // ------------------------------------------------------------------
    // Decision 5: joining as an Apprentice
    // ------------------------------------------------------------------

    /// The extra action that makes the education result an Apprenticeship.
    /// (brotherhood.py: apprentice_actions; registered into D5Education.)
    let apprenticeActions (ctx: DecisionContext) : ExtraActionItem list =
        match ctx.state.result with
        | None -> []
        | Some result ->
            if not (canJoin ctx.character) then []
            elif Tables.getString "name" result = APPRENTICESHIP then []
            else
                [ { id = JOIN_APPRENTICE
                    label =
                        "Join the Brotherhood as an Apprentice (replaces your education result and its adolescent event)"
                    lp = 0 } ]

    /// Join as an Apprentice: the Brotherhood Apprenticeship education and a
    /// Brotherhood adolescent event replace the step's whole result.
    ///
    /// Returns None for an action id that is not the apprentice joining, so the
    /// Heretic hook gets its chance (the D5Education hook contract), where the
    /// Python original raised DecisionError("Unknown action").
    ///
    /// Note: the Python original also set character.affiliation = JOIN here so
    /// that a re-rolled / picked adolescent event routes to the Brotherhood
    /// table. The F# capability commands return only the new result JsonObject
    /// and never touch the character, so the affiliation is set in apply
    /// (applyApprentice -> join) instead; the adolescent event itself is rolled
    /// on the Brotherhood table explicitly below.
    let apprenticeRun (ctx: DecisionContext) (extraId: string) : JsonObject option =
        if extraId <> JOIN_APPRENTICE then None
        else
            let block =
                Tables.educationByName APPRENTICESHIP
                |> Option.defaultWith (fun () -> decisionError $"No education: {APPRENTICESHIP}")
            let result = JsonObject()
            result.["column"] <- JsonBuild.strNode "C"
            result.["roll"] <-
                block.["roll"] |> Option.ofObj |> Option.map (fun n -> n.DeepClone()) |> Option.toObj
            result.["name"] <- JsonBuild.strNode APPRENTICESHIP
            result.["data"] <- block.DeepClone()
            result.["join_brotherhood"] <- JsonBuild.boolNode true
            if ctx.character.free then
                // the free method: the Brotherhood adolescent event is picked
                // from its table as a pending pick
                result.["stage"] <- JsonBuild.strNode "event"
                Some result
            else
                let roll = Dice.d20 ctx.rng + Dice.d20 ctx.rng
                let row = Tables.adolescentEventFor (Some JOIN) roll
                result.["adolescent_roll"] <- JsonBuild.intNode roll
                result.["adolescent_event"] <- JsonBuild.strNode (Tables.getString "event" row)
                result.["adolescent_traits"] <- JsonBuild.strNode (Tables.getString "traits" row)
                result.["adolescent_effects"] <- JsonBuild.strNode (Tables.getString "effects" row)
                match row.["mech"] with
                | :? JsonObject as mech when mech.Count > 0 ->
                    result.["adolescent_mech"] <- EventMech.resolveMechRandom ctx.rng mech result
                | _ -> ()
                Some result

    /// Apply the joining once the education result is known (replayable).
    let applyApprentice (c: Character) (result: JsonObject) : Character =
        if result.Count = 0 || c.brotherhood.rank.IsSome then c
        elif not (jsonTruthy result.["join_brotherhood"])
             && Tables.getString "name" result <> APPRENTICESHIP then c
        else join "Apprentice" c

    // ------------------------------------------------------------------
    // Joining at the start of a career phase (the CareerHub)
    // ------------------------------------------------------------------

    /// The CareerHub option that joins the Brotherhood before a career roll.
    let careerJoinOption (c: Character) : OptionItem list =
        if not (canJoin c) then []
        else
            [ { id = JOIN_CAREER
                label =
                    "Join the Brotherhood (Book of Law and Brother talents, vow of poverty; replaces the Citizen talent)"
                lp = 0
                action = "pick"
                note = None } ]

    /// The CareerHub result of the joining option; None for the other ones.
    let careerJoinResult (optionId: string) : JsonObject option =
        if optionId <> JOIN_CAREER then None
        else
            let result = JsonObject()
            result.["target"] <- JsonBuild.strNode "career"
            result.["join"] <- JsonBuild.strNode JOIN
            Some result

    /// Apply a joining made at the start of a career phase (CareerHub).
    let applyCareerJoin (c: Character) (result: JsonObject) : Character =
        if Tables.getString "join" result = JOIN then join "Lay-Brother" c
        else c

    /// The Book of Law's vow of poverty outlives the career that pays.
    let afterCareerPhase (c: Character) : Character =
        if c.affiliation = Some JOIN && c.earningsRating <> 0 then
            Character.log "Vow of poverty: the Earnings Rating stays at zero"
                { c with earningsRating = 0 }
        else c

    // ------------------------------------------------------------------
    // Decision 7 and Decision 8: the Art
    // ------------------------------------------------------------------

    /// A Brother studies a single Aspect of the Art unless his Iconic Career
    /// says otherwise (the Mystic career allows every Aspect).
    let noteIconicCareer (c: Character) (career: JsonObject) : Character =
        if c.affiliation <> Some JOIN || c.brotherhood.artForbidden then c
        elif not ((Tables.getString "special" career).Contains("single Aspect")) then c
        else
            let c = { c with brotherhood = { c.brotherhood with aspectLocked = true } }
            let careerName = Tables.getString "career" career
            Character.log
                $"{careerName}: one Aspect of the Art only, for the rest of the character's life"
                c

    /// Whether an iconic career forces a single Aspect of the Art.
    let careerLocksAspect (career: JsonObject) : bool =
        (Tables.getString "special" career).Contains("single Aspect")

    /// The choice spec for picking an Aspect of the Art, when one is owed.
    ///
    /// Shown when the character is locked to a single Aspect (a Mortificator or
    /// Inquisitor iconic career, or the "A Natural Gift" event) but has not
    /// chosen which one yet.
    let aspectChoiceSpec (c: Character) : ChoiceSpec option =
        let state = c.brotherhood
        if not state.aspectLocked || state.aspect.IsSome || state.artForbidden then None
        else
            Some {
                Choices.defaultSpec with
                    name = "art_aspect"
                    label = "Aspect of the Art (locked to this one from now on)"
                    kind = ChoiceKind.Select
                    count = Some 1
                    options = Tables.aspectNames () }

    /// Record the chosen Aspect of the Art (replayable via the choices).
    let applyAspectChoice (c: Character) (choices: ChoiceMap) (spec: ChoiceSpec option) : Character =
        match spec with
        | None -> c
        | Some s ->
            if not (Map.containsKey s.name choices) then
                // archived before the Aspect choice existed; nothing to replay
                c
            else
                let aspect =
                    match Choices.choiceValue choices s.name (Some s) with
                    | ChoiceAnswer.Text a -> a
                    | _ -> decisionError $"Invalid choice for {s.name}"
                let c = Character.chooseAspect aspect c
                Character.log
                    $"Aspect of the Art: {aspect} — talents and powers from any other Aspect are out of reach from now on"
                    c

    /// Decision 8: an Art event lets the character take the Mystic talent.
    let artTalentOption (c: Character) (options: string list) : string list =
        let state = c.brotherhood
        if List.contains "Mystic" options || List.contains "Mystic" c.talents then options
        elif state.mayBuyMystic && not state.artForbidden then options @ [ "Mystic" ]
        else options

    /// The vow of poverty: a Brother may not hold assets.
    let refuseAssets (c: Character) (assets: int) : unit =
        if assets <> 0 && c.affiliation = Some JOIN then
            decisionError
                "A Brother may not possess assets (Book of Law): spend the Life point on skills instead"

    // ------------------------------------------------------------------
    // Hook registrations (run when this module is first used, before any
    // Brotherhood rule is applied — see CareerRules.fs/CareerHooks and
    // D5Education.fs for the declaring side)
    // ------------------------------------------------------------------

    do CareerHooks.registerAspectChoiceSpec aspectChoiceSpec
    do CareerHooks.registerApplyAspectChoice applyAspectChoice
    do CareerHooks.registerAfterCareerPhase afterCareerPhase
    do CareerHooks.registerCareerJoinOption careerJoinOption
    do CareerHooks.registerCareerJoinResult careerJoinResult
    do CareerHooks.registerApplyCareerJoin applyCareerJoin
    do D5Education.registerBrotherhoodApprentice apprenticeActions apprenticeRun applyApprentice
