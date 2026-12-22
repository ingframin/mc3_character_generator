namespace MC3.Engine.Decisions

open System
open System.Text.Json.Nodes
open System.Text.RegularExpressions
open MC3.Engine

/// <summary>
/// The Heretic rules of the Dark Soul book (Cults and Heretics, chapter 05)
/// and of the core rulebook's Heretic Iconic Career (chapter 05, p. 58).
/// (Port of heretic.py.)
///
/// A character of any birth faction may become a Heretic at the start of his
/// Education or of any Career phase, with the GM's permission: he keeps his
/// faction, his Citizen talent and his careers, records the cult in
/// Character.affiliation and gains Secret Kohort, an Ally, one Dark Gift and an
/// extra Elective skill option from his cult. Every such phase then also checks
/// the two event dice -- both odd rolls on the Negative Heretic Events Table,
/// both even on the Positive one.
///
/// The career and education steps reach these rules through the late-bound
/// hooks in CareerHooks (CareerRules.fs) and D5Education.fs, and the event-mech
/// Rank effect through EventMech.registerHereticPromote; this module registers
/// all of them from the top-level 'do' bindings at the bottom (the same pattern
/// the Python package breaks with function-level imports). Decision 7 references
/// the conversion functions (isHeretic, cultOf, widen, enterIconic,
/// iconicOverlay) directly, so this module is compiled before it.
///
/// Creation only enters Rank 1, moves the Rank for the Chosen and Failure
/// events and for the Heretic iconic careers, and records what the tables
/// grant. Every rule is a pure Character -&gt; Character transformation.
///
/// Life-point contract: the extra actions that cost Life points (avoid /
/// positive) embed the new total pending Life points of the step as
/// "lp_spent" in the returned result JsonObject; the controller sets
/// state.pendingLp from it (the same convention as the Decision 7 entry test).
/// </summary>
module Heretic =

    /// The affiliation, and the event-table key, the Dark Soul book uses.
    let AFFILIATION = "Heretic"

    /// A Rank requirement naming a skill rank: "Command Focus 1".
    let private skillRankRegex =
        Regex(@"^(?<skill>.+?) (?<kind>Expertise|Focus) (?<rank>[0-9]+)$")

    /// A career-table option id: "A|Corporate Worker".
    let private columnPickRegex = Regex(@"^[AB]\|")

    /// The keys a phase's Heretic event leaves in the decision result.
    let private eventKeys =
        [ "heretic_table"; "heretic_roll"; "heretic_event"
          "heretic_effects"; "heretic_mech"; "heretic_avoided" ]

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

    /// Read a JSON array of strings.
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

    /// Read a JSON array of string arrays (the Rank requirements groups).
    let private readGroups (node: JsonNode) : string list list =
        match node with
        | :? JsonArray as arr ->
            arr
            |> Seq.choose (fun groupNode ->
                match groupNode with
                | :? JsonArray as group -> Some (readStringList group)
                | _ -> None)
            |> Seq.toList
        | _ -> []

    // ------------------------------------------------------------------
    // Cults
    // ------------------------------------------------------------------

    /// A Heretic keeps his birth faction; the cult is an affiliation.
    let isHeretic (c: Character) : bool = c.affiliation = Some AFFILIATION

    let cults () : JsonObject list =
        Tables.hereticCults ()
        |> Seq.choose (fun item -> match item with :? JsonObject as o -> Some o | _ -> None)
        |> Seq.toList

    /// The cult row of a Dark Apostle, if it is one.
    let cultOf (apostle: string option) : JsonObject option =
        match apostle with
        | None -> None
        | Some a when String.IsNullOrEmpty a -> None
        | Some a -> cults () |> List.tryFind (fun c -> Tables.getString "apostle" c = a)

    let cultOfCharacter (c: Character) : JsonObject option = cultOf c.heretic.cult

    // ------------------------------------------------------------------
    // Ranks
    // ------------------------------------------------------------------

    /// The Rank table row for a Rank; above 10 they all share the last row.
    let rankEntry (rank: int) : JsonObject option =
        let rows =
            Tables.hereticRanks ()
            |> Seq.choose (fun item -> match item with :? JsonObject as o -> Some o | _ -> None)
            |> Seq.toList
        if rank > 10 then List.tryLast rows
        else rows |> List.tryFind (fun r -> Tables.getInt "rank" r = rank)

    /// A Rank requirement: "Skill Expertise N", "Skill Focus N", or any other
    /// written prerequisite the shared matcher knows.
    let rankPrereqMet (c: Character) (prereq: string) : bool =
        let m = skillRankRegex.Match(prereq.Trim())
        if not m.Success then Prerequisites.prereqMet c prereq
        else
            let skillName = m.Groups.["skill"].Value
            let kind = m.Groups.["kind"].Value
            let rank = int m.Groups.["rank"].Value
            let skill = Character.skill skillName c
            let value = if kind = "Expertise" then skill.expertise else skill.focus
            value >= rank

    /// Rank requirements: every listed group is an "any one of these" list.
    let requirementsMet (c: Character) (entry: JsonObject) : bool =
        let groups = readGroups entry.["requirements"]
        let groups =
            match entry.["cult_rank"] with
            | :? JsonValue as v ->
                match v.TryGetValue<string>() with
                | true, cultRank when not (String.IsNullOrEmpty cultRank) ->
                    match cultOfCharacter c with
                    | Some cult ->
                        match cult.["ranks"] with
                        | :? JsonObject as ranks ->
                            match ranks.[cultRank] with
                            | :? JsonObject as row ->
                                groups @ [ Tables.getStringList "requirements" row ]
                            | _ -> groups
                        | _ -> groups
                    | None -> groups
                | _ -> groups
            | _ -> groups
        let groups = groups |> List.filter (fun g -> not (List.isEmpty g))
        groups
        |> List.forall (fun group -> group |> List.exists (fun p -> rankPrereqMet c p))

    /// The Patron Apostle's benefit options for a Rank of the cult.
    let cultBenefits (c: Character) (entry: JsonObject) : string list =
        match cultOfCharacter c with
        | None -> []
        | Some cult ->
            match entry.["cult_rank"] with
            | :? JsonValue as v ->
                match v.TryGetValue<string>() with
                | true, cultRank when not (String.IsNullOrEmpty cultRank) ->
                    match cult.["ranks"] with
                    | :? JsonObject as ranks ->
                        match ranks.[cultRank] with
                        | :? JsonObject as row -> Tables.getStringList "benefits" row
                        | _ -> []
                    | _ -> []
                | _ -> []
            | _ -> []

    /// Move the Heretic's Rank by `steps`. Pure.
    ///
    /// The book enters a Rank only once its requirements are met: a promotion
    /// during creation that misses them waits for them. A failure at Rank 1
    /// instead sends the Heretic to the Sacristan for his next career phase.
    /// Registered into EventMech.registerHereticPromote.
    let promote (c: Character) (steps: int) : Character =
        if not (isHeretic c) then c
        elif steps < 0 then
            if c.heretic.rank > 1 then
                let newRank = c.heretic.rank - 1
                let entry = rankEntry newRank
                let pds =
                    match entry with
                    | Some e ->
                        let v = Tables.getInt "personal_dark_symmetry" e
                        if v <> 0 then v else c.heretic.personalDarkSymmetry
                    | None -> c.heretic.personalDarkSymmetry
                let title = match entry with Some e -> Tables.getString "title" e | None -> ""
                let c =
                    { c with heretic =
                                { c.heretic with rank = newRank; personalDarkSymmetry = pds } }
                Character.log $"Heretic Rank reduced to {newRank} ({title})" c
            else
                let c = { c with heretic = { c.heretic with mustServeAsSacristan = true } }
                Character.log "Heretic Rank 1: the next career phase must be spent as a Sacristan" c
        else
            let rec promoteSteps (remaining: int) (c: Character) : Character =
                if remaining <= 0 then c
                else
                    match rankEntry (c.heretic.rank + 1) with
                    | None -> c // no such Rank; the promotion stops (Python: return)
                    | Some entry ->
                        let rank = Tables.getInt "rank" entry
                        let title = Tables.getString "title" entry
                        if not (requirementsMet c entry) then
                            // deferred: the next iteration tries the same Rank again
                            let c =
                                Character.log
                                    $"Heretic Rank {rank} ({title}) deferred: requirements not met"
                                    c
                            promoteSteps (remaining - 1) c
                        else
                            let pds =
                                let v = Tables.getInt "personal_dark_symmetry" entry
                                if v <> 0 then v else c.heretic.personalDarkSymmetry
                            let c =
                                { c with heretic =
                                            { c.heretic with rank = rank; personalDarkSymmetry = pds } }
                            let giftCount = Tables.getInt "gifts" entry
                            let endowCount = Tables.getInt "endowments" entry
                            let c =
                                [ 1 .. giftCount ]
                                |> List.fold (fun c _ -> Character.gainGift None c) c
                            let c =
                                [ 1 .. endowCount ]
                                |> List.fold (fun c _ -> Character.gainEndowment None c) c
                            let benefits = Tables.getString "benefits" entry
                            let c = Character.log $"Heretic Rank {rank} ({title}): {benefits}" c
                            let cb = cultBenefits c entry
                            let c =
                                if List.isEmpty cb then c
                                else
                                    Character.log
                                        ("Heretic: cult benefit to choose — " + String.concat " / " cb)
                                        c
                            let safeLimit =
                                HereticState.safeLimit (Character.attr "Mental Strength" c) c.heretic
                            let c =
                                Character.log $"Safe limit for Gifts and Endowments: {safeLimit}" c
                            promoteSteps (remaining - 1) c
            promoteSteps steps c

    // ------------------------------------------------------------------
    // The Heretic Event Tables
    // ------------------------------------------------------------------

    let clearEvent (result: JsonObject) : unit =
        eventKeys |> List.iter (fun k -> result.Remove(k) |> ignore)

    /// Resolve the mech parts that need dice at roll time, so apply() can
    /// replay the recorded outcome. Returns a fresh mech JsonObject.
    let resolveRandom (rng: Random) (mech: JsonObject) (c: Character) : JsonObject =
        let newMech = JsonObject()
        for kvp in mech do
            newMech.[kvp.Key] <- if isNull kvp.Value then null else kvp.Value.DeepClone()
        match newMech.["heretic_contact_random"] with
        | :? JsonArray as arr ->
            newMech.Remove("heretic_contact_random") |> ignore
            let options = readStringList arr
            let contact = Dice.pick rng options
            let contactText = if Some contact = c.faction then "the Cartel" else contact
            newMech.["heretic_contact"] <- JsonBuild.strNode contactText
        | _ -> ()
        newMech

    /// Roll 1d20 on the Positive or the Negative Heretic Events Table,
    /// merging the outcome into the result builder (transient).
    let rollTable (rng: Random) (c: Character) (result: JsonObject) (which: string) : unit =
        let roll = Dice.d20 rng
        let rows =
            match Tables.hereticEvents().[which] with
            | :? JsonArray as arr -> arr
            | _ -> decisionError $"No Heretic event table: {which}"
        let row =
            rows
            |> Seq.tryPick (fun item ->
                match item with
                | :? JsonObject as r when Tables.getInt "roll" r = roll -> Some r
                | _ -> None)
            |> Option.defaultWith (fun () ->
                decisionError $"No {which} Heretic event for roll {roll}")
        clearEvent result
        result.["heretic_table"] <- JsonBuild.strNode which
        result.["heretic_roll"] <- JsonBuild.intNode roll
        result.["heretic_event"] <- JsonBuild.strNode (Tables.getString "event" row)
        result.["heretic_effects"] <- JsonBuild.strNode (Tables.getString "effects" row)
        match row.["mech"] with
        | :? JsonObject as mech when mech.Count > 0 ->
            result.["heretic_mech"] <- resolveRandom rng mech c
        | _ -> ()

    /// The parity check of a phase: two d20s, both odd rolls on the Negative
    /// table, both even on the Positive one, mixed dice on neither.
    let rollPhaseEvent (rng: Random) (c: Character) (result: JsonObject) : unit =
        let first = Dice.d20 rng
        let second = Dice.d20 rng
        let dice = JsonArray()
        dice.Add(JsonBuild.intNode first)
        dice.Add(JsonBuild.intNode second)
        result.["heretic_dice"] <- dice
        if first % 2 = 1 && second % 2 = 1 then rollTable rng c result "negative"
        elif first % 2 = 0 && second % 2 = 0 then rollTable rng c result "positive"

    /// Roll 1d20 on the optional Recruitment Table (story, no effect).
    let recruitment (rng: Random) (result: JsonObject) : unit =
        let roll = Dice.d20 rng
        let rows =
            match Tables.hereticEvents().["recruitment"] with
            | :? JsonArray as arr -> arr
            | _ -> decisionError "No recruitment table"
        match Tables.findRow rows roll with
        | None -> decisionError $"No recruitment story for roll {roll}"
        | Some row ->
            result.["heretic_recruitment"] <- JsonBuild.intNode roll
            result.["heretic_recruitment_story"] <-
                JsonBuild.strNode (Tables.getString "effects" row)

    /// Apply and log the recorded Heretic event of a phase (never rolls). Pure.
    let applyPhaseEvent (c: Character) (result: JsonObject) : Character =
        let c =
            if jsonTruthy result.["heretic_avoided"] then
                Character.log "Heretic event avoided with a Life point" c
            else c
        if not (jsonTruthy result.["heretic_table"]) then c
        else
            let mech =
                match result.["heretic_mech"] with
                | :? JsonObject as m -> m
                | _ -> JsonObject()
            let c = EventMech.applyEventMech c mech
            let table = Tables.getString "heretic_table" result
            let roll = Tables.getInt "heretic_roll" result
            let eventText = Tables.getString "heretic_event" result
            let effects = Tables.getString "heretic_effects" result
            Character.log $"Heretic event ({table} {roll}): {eventText}. {effects}" c

    // ------------------------------------------------------------------
    // Becoming a Heretic (Decision 5 and Decision 6)
    // ------------------------------------------------------------------

    /// The conversion itself: affiliation, cult membership, an Ally, the
    /// Secret Kohort talent and the Dark Gifts granted (a cult join names one
    /// Gift; the core book's Heretic Iconic Career earns several instead of
    /// talents). Shared by every path that makes a character a Heretic.
    let private convert (c: Character) (apostle: string option) (gifts: string option list) : Character =
        match cultOf apostle with
        | None ->
            let apostleText = match apostle with Some a -> a | None -> "None"
            decisionError $"Unknown Dark Apostle: {apostleText}"
        | Some cult ->
            let apostleName = Tables.getString "apostle" cult
            let ally = $"A higher-ranking {apostleName} cultist (handler, tutor and contact)"
            let c = { c with affiliation = Some AFFILIATION }
            let c = Character.joinHeretic apostleName ally c
            let c = Talents.gain c "Secret Kohort"
            let c = (c, gifts) ||> List.fold (fun c gift -> Character.gainGift gift c)
            let c =
                Character.log
                    "Secret Kohort: immune to Corruption, and Willpower tests against Fear caused by Dark Legion creatures are one step easier"
                    c
            let factionText = match c.faction with Some f -> f | None -> "None"
            let allyText = match c.heretic.ally with Some a -> a | None -> "None"
            let c =
                Character.log
                    $"Heretic: keeps {factionText} as faction, its Citizen talent and its careers; Ally: {allyText}"
                    c
            let elective = Tables.getStringList "elective skills" cult
            Character.log
                ("Heretic: extra Elective skill option from the cult: " + String.concat " or " elective)
                c

    /// Become a Heretic through a cult join (Decision 5 or 6): affiliation,
    /// Secret Kohort, an Ally, Rank 1 and one Dark Gift of the Dark Symmetry
    /// patterns.
    let enter (c: Character) (apostle: string) (gift: string option) : Character =
        convert c (Some apostle) [ gift ]

    /// Become a Heretic through the core book's Heretic Iconic Career
    /// (p. 58): the same conversion, but the entry earns Dark Gifts instead of
    /// talents, as many as the chosen difficulty.
    let enterIconic (c: Character) (apostle: string option) (gifts: string list) : Character =
        let c = convert c apostle (gifts |> List.map Some)
        Character.log
            $"Heretic Iconic Career: {List.length gifts} Dark Gift(s) gained instead of talents"
            c

    /// Declare the cult this phase joins, then roll the phase's Heretic event;
    /// the character itself is changed by apply() only. Mutates the result
    /// builder (transient).
    let private joinCult (ctx: DecisionContext) (result: JsonObject) (apostle: string) : unit =
        if cultOf (Some apostle) |> Option.isNone then
            decisionError $"Unknown Dark Apostle: {apostle}"
        clearEvent result
        result.["heretic_cult"] <- JsonBuild.strNode apostle
        rollPhaseEvent ctx.rng ctx.character result

    /// Charge a Life point to the step; returns the new total pending LP.
    /// (apply() charges the total once, from the recorded input.)
    let private pay (ctx: DecisionContext) (cost: int) : int =
        let available = ctx.character.lifePoints - ctx.state.pendingLp
        if cost > available then notEnoughLifePoints available "Heretic action"
        ctx.state.pendingLp + cost

    /// The Heretic actions of a resolved step: join a cult, roll on the
    /// Recruitment Table, buy the tables' Life-point tricks, and (on a career)
    /// exchange the career's Talent for a Dark Gift.
    let extraActions (c: Character) (phase: string) (result: JsonObject option) : ExtraActionItem list =
        match result with
        | None -> []
        | Some res when res.Count = 0 -> []
        | Some res ->
            if not (isHeretic c) && not (jsonTruthy res.["heretic_cult"]) then
                cults ()
                |> List.map (fun cult ->
                    let apostle = Tables.getString "apostle" cult
                    { id = $"join|{apostle}"
                      label = $"Become a Heretic (cult of {apostle})"
                      lp = 0 })
            else
                let out = ResizeArray<ExtraActionItem>()
                if not (jsonTruthy res.["heretic_recruitment"]) then
                    out.Add({ id = "recruit"
                              label = "Roll on the Heretic Recruitment Table"
                              lp = 0 })
                if phase = "career" && not (jsonTruthy res.["talent_traded"]) then
                    out.Add({ id = "trade"
                              label = "Exchange this career's Talent for a Dark Gift"
                              lp = 0 })
                if c.free then
                    // the free method has no Life points to spend on the tables' tricks
                    List.ofSeq out
                else
                    if Tables.getString "heretic_table" res = "negative" then
                        out.Add({ id = "avoid"
                                  label = "Spend 1 Life point to avoid the Negative Heretic Events Table"
                                  lp = 1 })
                    if Tables.getString "heretic_table" res <> "positive" then
                        out.Add({ id = "positive"
                                  label = "Spend 1 Life point to roll on the Positive Heretic Events Table"
                                  lp = 1 })
                    List.ofSeq out

    /// Run one Heretic action; its dice are rolled here and stored in the
    /// decision's result, so apply() replays them without rolling. Returns the
    /// new result; actions that charge Life points embed the new total pending
    /// LP as "lp_spent" for the controller.
    let runExtra (ctx: DecisionContext) (extraId: string) : JsonObject option =
        let result =
            ctx.state.result
            |> Option.defaultWith (fun () -> decisionError "Roll or pick a result first.")
        // work on a fresh copy so the recorded state is never mutated in place
        let working = result.DeepClone() :?> JsonObject
        let sep = extraId.IndexOf('|')
        let kind = if sep < 0 then extraId else extraId.Substring(0, sep)
        let argument = if sep < 0 then "" else extraId.Substring(sep + 1)
        match kind with
        | "join" ->
            joinCult ctx working argument
            Some working
        | "positive" ->
            let newPending = pay ctx 1
            rollTable ctx.rng ctx.character working "positive"
            working.["lp_spent"] <- JsonBuild.intNode newPending
            Some working
        | "avoid" ->
            let newPending = pay ctx 1
            clearEvent working
            working.["heretic_avoided"] <- JsonBuild.boolNode true
            working.["lp_spent"] <- JsonBuild.intNode newPending
            Some working
        | "recruit" ->
            recruitment ctx.rng working
            Some working
        | "trade" ->
            working.["talent_traded"] <- JsonBuild.boolNode true
            Some working
        | _ -> decisionError $"Unknown action: {extraId}"

    /// Replay a phase's Heretic effects: the join, the Gifts the player named,
    /// the recruitment story and the phase's Heretic event. Pure. The two
    /// wrappers read the named Gifts from the choice representation each
    /// caller uses (CareerHooks uses a ChoiceMap, D5Education raw JSON).
    let private applyOverlayCore (c: Character) (result: JsonObject)
                                 (hereticGift: string option) (talentGift: string option) : Character =
        let c =
            if jsonTruthy result.["heretic_cult"] && not (isHeretic c) then
                enter c (Tables.getString "heretic_cult" result) hereticGift
            else c
        let c =
            if jsonTruthy result.["talent_traded"] then
                let c = Character.gainGift talentGift c
                Character.log "Exchanged this career's Talent for a Dark Gift" c
            else c
        let c =
            if jsonTruthy result.["heretic_recruitment"] then
                let roll = Tables.getInt "heretic_recruitment" result
                let story = Tables.getString "heretic_recruitment_story" result
                Character.log $"Recruited to the cult ({roll}): {story}" c
            else c
        let c =
            if Tables.getString "career" result = "Sacristan" then
                { c with heretic = { c.heretic with mustServeAsSacristan = false } }
            else c
        let c =
            if Tables.getString "career" result = "Unemployed" && isHeretic c then
                Character.log "Heretic: unemployment is only worth it as part of a larger scheme" c
            else c
        applyPhaseEvent c result

    /// apply_overlay reading the named Gifts from a ChoiceMap (CareerHooks).
    let applyOverlayChoiceMap (c: Character) (result: JsonObject) (choices: ChoiceMap) : Character =
        let readText (name: string) : string option =
            match Map.tryFind name choices with
            | Some (ChoiceAnswer.Text s) when s <> "" -> Some s
            | _ -> None
        applyOverlayCore c result (readText "heretic_gift") (readText "talent_gift")

    /// apply_overlay reading the named Gifts from raw JSON choices (D5Education).
    let applyOverlayMap (c: Character) (result: JsonObject) (choices: Map<string, JsonNode>) : Character =
        let readText (name: string) : string option =
            match Map.tryFind name choices with
            | Some (:? JsonValue as v) ->
                match v.TryGetValue<string>() with
                | true, s when s <> "" -> Some s
                | _ -> None
            | _ -> None
        applyOverlayCore c result (readText "heretic_gift") (readText "talent_gift")

    /// The Heretic parity check of a career phase (empty for other characters).
    let careerEvents (rng: Random) (c: Character) : JsonObject =
        let result = JsonObject()
        if isHeretic c then
            rollPhaseEvent rng c result
        result

    /// A Heretic iconic career raises the Rank by one and may grant a Gift.
    let iconicOverlay (c: Character) (career: JsonObject) (result: JsonObject) : Character =
        if not (isHeretic c) then c
        else
            let granted =
                match career.["granted_dark_gifts"] with
                | :? JsonArray as arr -> readStringList arr
                | _ ->
                    match career.["granted_dark_gift"] with
                    | :? JsonValue as v ->
                        match v.TryGetValue<string>() with
                        | true, s -> [ s ]
                        | _ -> []
                    | _ -> []
            let c =
                (c, granted)
                ||> List.fold (fun c gift ->
                    if List.contains gift c.heretic.gifts then c
                    else Character.gainGift (Some gift) c)
            let c = applyPhaseEvent c result
            let hereticCareers =
                Tables.iconicCareersHeretic ()
                |> Seq.choose (fun item ->
                    match item with
                    | :? JsonObject as o -> Some (Tables.getString "career" o)
                    | _ -> None)
                |> Set.ofSeq
            let careerName = Tables.getString "career" career
            if Set.contains careerName hereticCareers then
                let c = Character.log $"Heretic Iconic Career {careerName}: Rank up" c
                promote c 1
            else c

    // ------------------------------------------------------------------
    // Choice specs and career options
    // ------------------------------------------------------------------

    /// Add the cult's skills to the Elective menu: the book widens the choice
    /// of Elective skills, it does not add a second pick.
    let widen (spec: ChoiceSpec) (cult: JsonObject) : ChoiceSpec =
        let extra = Tables.getStringList "elective skills" cult
        let options =
            (spec.options, extra)
            ||> List.fold (fun acc s -> if List.contains s acc then acc else acc @ [ s ])
        { spec with options = options }

    /// The specs that name the Dark Gifts a phase grants.
    let giftSpecs (c: Character) (result: JsonObject) : ChoiceSpec list =
        let out = ResizeArray<ChoiceSpec>()
        if jsonTruthy result.["heretic_cult"] then
            out.Add({
                Choices.defaultSpec with
                    name = "heretic_gift"
                    label = "Dark Gift from the Dark Symmetry patterns"
                    kind = ChoiceKind.Select
                    count = Some 1
                    options = Tables.darkGifts () })
        if jsonTruthy result.["talent_traded"] then
            // the exchange allows the general list or the Patron Apostle's
            // Pattern (Dark Soul: "either from the Dark Symmetry or from his
            // Patron Apostle's Pattern")
            let options = Tables.darkGifts () @ Tables.darkGiftPattern c.heretic.cult
            out.Add({
                Choices.defaultSpec with
                    name = "talent_gift"
                    label = "Dark Gift from the exchanged Talent (Dark Symmetry or the Patron Apostle's Pattern)"
                    kind = ChoiceKind.Select
                    count = Some 1
                    options = options })
        List.ofSeq out

    /// Adjust a step's choice specs for a Heretic phase: the cult's extra
    /// Elective skills, the Gift that replaces an exchanged Talent, and the
    /// Gift the new Heretic names.
    let choiceSpecs (c: Character) (result: JsonObject option) (specs: ChoiceSpec list) : ChoiceSpec list =
        match result with
        | None -> specs
        | Some res when res.Count = 0 -> specs
        | Some res ->
            let cult = cultOf (CareerTables.tryGetString "heretic_cult" res)
            let out =
                specs
                |> List.choose (fun spec ->
                    if spec.name = "elective_skills" && cult.IsSome then
                        Some (widen spec cult.Value)
                    elif spec.name = "talent" && jsonTruthy res.["talent_traded"] then
                        None // the Talent was exchanged for a Dark Gift
                    else Some spec)
            out @ giftSpecs c res

    /// The Sacristan career option (the Heretic's own Primary Career).
    let private sacristanOption (state: HereticState) : OptionItem =
        let mutable lp = if state.mustServeAsSacristan then 0 else 1
        if state.arrogant && not state.mustServeAsSacristan then
            lp <- lp + 1
        let label =
            if state.mustServeAsSacristan then
                "Sacristan (Heretic Primary Career; required after your failure)"
            elif state.arrogant then
                "Sacristan (Heretic Primary Career; Arrogant: one Life point more)"
            else
                "Sacristan (Heretic Primary Career)"
        { id = "heretic|Sacristan"; label = label; lp = lp; action = "pick"; note = None }

    /// The Heretic's career options: any Heretic may enter the Sacristan, and
    /// the Employment Program and Arrogant events change what the rest cost.
    let careerOptions (c: Character) (options: OptionItem list) : OptionItem list =
        if not (isHeretic c) then options
        else
            let state = c.heretic
            let out =
                options
                |> List.map (fun option ->
                    let mutable lp = option.lp
                    if state.arrogant && lp <> 0 && not (option.id.StartsWith("free|")) then
                        lp <- lp + 1
                    if state.freeCareerColumns && lp <> 0 && columnPickRegex.IsMatch(option.id) then
                        lp <- 0
                    if lp <> option.lp then { option with lp = lp } else option)
            if state.mustServeAsSacristan then
                [ sacristanOption state ]
            else
                out @ [ sacristanOption state ]

    /// A Heretic profession off the career tables, shaped like a rolled row.
    let careerResult (name: string) : JsonObject =
        let column, row = CareerTables.careerRow name None
        let result = JsonObject()
        result.["column"] <- JsonBuild.strNode column
        result.["roll"] <- JsonBuild.intNode 0
        result.["career"] <- JsonBuild.strNode name
        result.["data"] <- row.DeepClone()
        result

    // ------------------------------------------------------------------
    // Hook registrations (run when this module is first used, before any
    // Heretic rule is applied — see CareerRules.fs/CareerHooks,
    // D5Education.fs and EventMech.fs for the declaring side)
    // ------------------------------------------------------------------

    // The Rank promotion rule the event-mech 'heretic_rank' effect needs.
    do EventMech.registerHereticPromote promote
    // The Dark Soul overlay of the career/education steps.
    do CareerHooks.registerHereticCareerOptions careerOptions
    do CareerHooks.registerHereticChoiceSpecs choiceSpecs
    do CareerHooks.registerHereticCareerEvents careerEvents
    do CareerHooks.registerHereticClearEvent clearEvent
    do CareerHooks.registerHereticExtraActions extraActions
    do CareerHooks.registerHereticRunExtra runExtra
    do CareerHooks.registerHereticCareerResult careerResult
    do CareerHooks.registerHereticApplyOverlay applyOverlayChoiceMap
    do D5Education.registerHereticOverlay extraActions runExtra choiceSpecs applyOverlayMap
