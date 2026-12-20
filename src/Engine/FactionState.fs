namespace MC3.Engine

open System
open System.Text.Json.Nodes

/// <summary>
/// Helpers for building JsonNode values from F# types on the export side
/// (the faction-state exports and Character.toDict), mirroring the reading
/// helpers in Tables. JSON null is represented by a null JsonNode reference.
/// These build fresh nodes, so an export never aliases live table rows.
/// </summary>
module JsonBuild =

    /// A JSON string.
    let strNode (s: string) : JsonNode =
        JsonValue.Create(s) :> JsonNode

    /// A JSON string, or JSON null for None.
    let optStrNode (s: string option) : JsonNode =
        match s with
        | Some v -> JsonValue.Create(v) :> JsonNode
        | None -> null

    /// A JSON number.
    let intNode (i: int) : JsonNode =
        JsonValue.Create(i) :> JsonNode

    /// A JSON boolean.
    let boolNode (b: bool) : JsonNode =
        JsonValue.Create(b) :> JsonNode

    /// A JSON array of strings.
    let strListNode (items: string list) : JsonNode =
        let arr = JsonArray()
        for s in items do
            arr.Add(JsonValue.Create(s) :> JsonNode)
        arr :> JsonNode

    /// A JSON object of string -> int.
    let intMapNode (m: Map<string, int>) : JsonNode =
        let obj = JsonObject()
        for kvp in m do
            obj.[kvp.Key] <- JsonValue.Create(kvp.Value) :> JsonNode
        obj :> JsonNode

    /// A JSON array of objects, deep-copied so the export never aliases the
    /// live table rows the entries came from.
    let objListNode (items: JsonObject list) : JsonNode =
        let arr = JsonArray()
        for o in items do
            arr.Add(o.DeepClone())
        arr :> JsonNode

    /// The text of a JSON value as a Python f-string would render it:
    /// strings as themselves, other primitives via their JSON text.
    let valueText (node: JsonNode) : string =
        match node with
        | null -> ""
        | :? JsonValue as v ->
            match v.TryGetValue<string>() with
            | true, s -> s
            | false, _ -> v.ToString()
        | _ -> node.ToString()

/// <summary>
/// Per-faction character state, as immutable records with camelCase fields.
///
/// The faction source books add state that only their own rules use. Each
/// state is an immutable record; its Python methods become pure functions in
/// the companion module. Functions that wrote to the shared journal in Python
/// return the journal lines alongside the new state — the Character
/// transformation (see Model) appends them to the character's background, so
/// the sheet shows one timeline.
///
/// Export: each module's `export` renders the state as flat keys, one per
/// field. A state whose field names would collide with another faction's (or
/// with a Character attribute) namespaces them (the Python `_export_prefix`)
/// or renames the colliding field (`_export_renames`); the journal is never
/// exported (`_export_skip`) because it already feeds `background`.
/// Character.toDict refuses a duplicate key rather than letting one faction
/// overwrite another.
/// </summary>

// ---------------------------------------------------------------------------
// Mishima: persecution, caste privileges, martial arts training.
// ---------------------------------------------------------------------------

type MishimaState = {
    persecutedReasons: string list
    persecutionImmunity: int      // one-shot immunity from event roll 36
    dishonouredCareers: string list
    martialArtsSchool: string option
    bonusMentalWounds: int
    woundsRowShift: int
    kiNegative: bool
    findMasterRerolls: int
    findMasterSuccess: bool
}

module MishimaState =

    let initial : MishimaState = {
        persecutedReasons = []
        persecutionImmunity = 0
        dishonouredCareers = []
        martialArtsSchool = None
        bonusMentalWounds = 0
        woundsRowShift = 0
        kiNegative = false
        findMasterRerolls = 0
        findMasterSuccess = false
    }

    /// Record a persecution. Returns the new state and the journal line.
    let addPersecution (reason: string) (state: MishimaState) : MishimaState * string list =
        { state with persecutedReasons = state.persecutedReasons @ [ reason ] },
        [ $"Persecution: {reason}" ]

    /// A d20 event roll of 5 or less means a samurai enemy. Returns the new
    /// state, whether the check triggers (and was not immunised), and any
    /// journal line.
    let checkPersecution (roll: int) (state: MishimaState) : MishimaState * bool * string list =
        if state.persecutionImmunity > 0 then
            { state with persecutionImmunity = state.persecutionImmunity - 1 },
            false,
            [ $"Persecution check (d20 {roll}) averted by earlier favour" ]
        else
            state, roll <= 5, []

    let export (state: MishimaState) : (string * JsonNode) list = [
        "persecuted_reasons", JsonBuild.strListNode state.persecutedReasons
        "persecution_immunity", JsonBuild.intNode state.persecutionImmunity
        "dishonoured_careers", JsonBuild.strListNode state.dishonouredCareers
        "martial_arts_school", JsonBuild.optStrNode state.martialArtsSchool
        "bonus_mental_wounds", JsonBuild.intNode state.bonusMentalWounds
        "wounds_row_shift", JsonBuild.intNode state.woundsRowShift
        "ki_negative", JsonBuild.boolNode state.kiNegative
        "find_master_rerolls", JsonBuild.intNode state.findMasterRerolls
        "find_master_success", JsonBuild.boolNode state.findMasterSuccess
    ]

// ---------------------------------------------------------------------------
// Capitol: Fame, Criminal Record and the military service track.
// ---------------------------------------------------------------------------

type CapitolState = {
    fame: int
    criminalRecord: bool
    corruptionSoakDelta: int
    woundsDelta: Map<string, int>
    militaryYears: int
}

module CapitolState =

    let initial : CapitolState = {
        fame = 0
        criminalRecord = false
        corruptionSoakDelta = 0
        woundsDelta = Map.empty
        militaryYears = 0
    }

    /// Award or lose Fame (never below zero). Returns the new state and the
    /// journal line (none for a zero change).
    let addFame (delta: int) (state: CapitolState) : CapitolState * string list =
        let fame = max 0 (state.fame + delta)
        let newState = { state with fame = fame }
        if delta = 0 then
            newState, []
        else
            let sign = if delta > 0 then "+" else ""
            newState, [ $"Fame {sign}{delta} (now {fame})" ]

    /// A Criminal Record reduces Fame to 0. Logged only when first gained.
    let gainCriminalRecord (state: CapitolState) : CapitolState * string list =
        if state.criminalRecord then
            state, []
        else
            { state with criminalRecord = true; fame = 0 },
            [ "Gained a Criminal Record (Fame reduced to 0)" ]

    let expungeCriminalRecord (state: CapitolState) : CapitolState * string list =
        if not state.criminalRecord then
            state, []
        else
            { state with criminalRecord = false }, [ "Criminal Record expunged" ]

    let addMilitaryYears (years: int) (state: CapitolState) : CapitolState =
        { state with militaryYears = state.militaryYears + years }

    let shiftWounds (row: string) (delta: int) (state: CapitolState) : CapitolState =
        let current = Map.tryFind row state.woundsDelta |> Option.defaultValue 0
        { state with woundsDelta = Map.add row (current + delta) state.woundsDelta }

    let export (state: CapitolState) : (string * JsonNode) list = [
        "fame", JsonBuild.intNode state.fame
        "criminal_record", JsonBuild.boolNode state.criminalRecord
        "corruption_soak_delta", JsonBuild.intNode state.corruptionSoakDelta
        "wounds_delta", JsonBuild.intMapNode state.woundsDelta
        "military_years", JsonBuild.intNode state.militaryYears
    ]

// ---------------------------------------------------------------------------
// Bauhaus: Noble House, Reserve service, Promotions, employment record.
// (No journal in Python: decisions update these fields and log themselves.)
// ---------------------------------------------------------------------------

type BauhausState = {
    nobleHouse: string option
    reserves: string option       // skill granted by Reserve service
    promotions: int
    firedCareers: string list
}

module BauhausState =

    let initial : BauhausState = {
        nobleHouse = None
        reserves = None
        promotions = 0
        firedCareers = []
    }

    let export (state: BauhausState) : (string * JsonNode) list = [
        "noble_house", JsonBuild.optStrNode state.nobleHouse
        "reserves", JsonBuild.optStrNode state.reserves
        "promotions", JsonBuild.intNode state.promotions
        "fired_careers", JsonBuild.strListNode state.firedCareers
    ]

// ---------------------------------------------------------------------------
// Cybertronic: Pillar, employee type and the XLR8 issue.
//
// Decision 3 replaces the social status with a Pillar (AEM, RDM or SWI) and
// an employee type: a VAC (Volunteer Associate Citizen) or a TIFF
// (Transferred In). Both drive the education and career tables, so they are
// kept here rather than read back from the status text.
// ---------------------------------------------------------------------------

type CybertronicState = {
    pillar: string option           // AEM, RDM or SWI
    employeeType: string option     // VAC or TIFF
    startingEarnings: int           // Earnings Rating set by Decision 3
    xlr8: string option             // Mark 1 (VAC) or Mark 2 (TIFF)
    cuirassier: bool                // GM approval only
    neoclone: string option         // model name, if the GM says so
}

module CybertronicState =

    let initial : CybertronicState = {
        pillar = None
        employeeType = None
        startingEarnings = 0
        xlr8 = None
        cuirassier = false
        neoclone = None
    }

    let export (state: CybertronicState) : (string * JsonNode) list = [
        "pillar", JsonBuild.optStrNode state.pillar
        "employee_type", JsonBuild.optStrNode state.employeeType
        "starting_earnings", JsonBuild.intNode state.startingEarnings
        "xlr8", JsonBuild.optStrNode state.xlr8
        "cuirassier", JsonBuild.boolNode state.cuirassier
        "neoclone", JsonBuild.optStrNode state.neoclone
    ]

// ---------------------------------------------------------------------------
// Whitestar: Federation Commendations, the household contact, Cadet service,
// and the record a Criminal Record leaves behind.
// ---------------------------------------------------------------------------

type WhitestarState = {
    commendations: int
    familyContact: bool        // Those Who Govern: family as a contact
    sdvcSkill: string option   // Stronghold Defence Volunteer Cadre
    criminalRecord: bool
    firedCareers: string list
    nameless: bool             // may freely take the Nameless career
    forcedIconic: string option // unemployment: Nameless or Waste Walker
}

module WhitestarState =

    let initial : WhitestarState = {
        commendations = 0
        familyContact = false
        sdvcSkill = None
        criminalRecord = false
        firedCareers = []
        nameless = false
        forcedIconic = None
    }

    /// Award or spend Federation Commendations (never below zero). Returns
    /// the new state and the journal line (none for a zero change).
    let addCommendations (delta: int) (reason: string) (state: WhitestarState) : WhitestarState * string list =
        let commendations = max 0 (state.commendations + delta)
        let newState = { state with commendations = commendations }
        if delta = 0 then
            newState, []
        else
            let sign = if delta > 0 then "+" else ""
            let note = if reason <> "" then $": {reason}" else ""
            newState, [ $"Federation Commendations {sign}{delta} (now {commendations}){note}" ]

    let gainCriminalRecord (state: WhitestarState) : WhitestarState * string list =
        if state.criminalRecord then
            state, []
        else
            { state with criminalRecord = true },
            [ "Gained a Criminal Record: Primary Careers restricted to Columns A and B" ]

    /// Record a firing: the career is listed once, but each firing is logged.
    let recordFiring (career: string option) (state: WhitestarState) : WhitestarState * string list =
        match career with
        | None -> state, []
        | Some c when c = "" -> state, []
        | Some c ->
            let newState =
                if List.contains c state.firedCareers then state
                else { state with firedCareers = state.firedCareers @ [ c ] }
            newState, [ $"Fired from {c}: may not continue in it" ]

    // _export_prefix = "whitestar_"
    let export (state: WhitestarState) : (string * JsonNode) list = [
        "whitestar_commendations", JsonBuild.intNode state.commendations
        "whitestar_family_contact", JsonBuild.boolNode state.familyContact
        "whitestar_sdvc_skill", JsonBuild.optStrNode state.sdvcSkill
        "whitestar_criminal_record", JsonBuild.boolNode state.criminalRecord
        "whitestar_fired_careers", JsonBuild.strListNode state.firedCareers
        "whitestar_nameless", JsonBuild.boolNode state.nameless
        "whitestar_forced_iconic", JsonBuild.optStrNode state.forcedIconic
    ]

// ---------------------------------------------------------------------------
// Brotherhood: rank, Directorate, vows and training in the Art.
//
// The Brotherhood is joined, not born into, so this state exists for every
// character and only has content once he has taken the Book of Law.
// ---------------------------------------------------------------------------

type BrotherhoodState = {
    rank: string option         // Apprentice or Lay-Brother
    sect: string option         // Directorate the contact/ally is in
    vows: string list
    artTrained: bool            // the Mystic talent of an Apprentice
    aspectLocked: bool          // a single Aspect of the Art, from now on
    aspect: string option       // the chosen Aspect, once picked
    mayBuyMystic: bool          // a career event allows the Mystic talent
    artForbidden: bool          // Art-Resistant: no Art powers, ever
    artPowerDiscount: bool      // Art powers cost half the experience
}

module BrotherhoodState =

    let initial : BrotherhoodState = {
        rank = None
        sect = None
        vows = []
        artTrained = false
        aspectLocked = false
        aspect = None
        mayBuyMystic = false
        artForbidden = false
        artPowerDiscount = false
    }

    /// Take a vow; a vow already taken is not recorded or logged twice.
    let takeVow (vow: string) (state: BrotherhoodState) : BrotherhoodState * string list =
        if List.contains vow state.vows then
            state, []
        else
            { state with vows = state.vows @ [ vow ] }, [ $"Vow: {vow}" ]

    /// Choose the single Aspect of the Art; this locks it from now on.
    let chooseAspect (aspect: string) (state: BrotherhoodState) : BrotherhoodState * string list =
        { state with aspect = Some aspect; aspectLocked = true },
        [ $"Aspect of the Art: {aspect}" ]

    let export (state: BrotherhoodState) : (string * JsonNode) list = [
        "rank", JsonBuild.optStrNode state.rank
        "sect", JsonBuild.optStrNode state.sect
        "vows", JsonBuild.strListNode state.vows
        "art_trained", JsonBuild.boolNode state.artTrained
        "aspect_locked", JsonBuild.boolNode state.aspectLocked
        "aspect", JsonBuild.optStrNode state.aspect
        "may_buy_mystic", JsonBuild.boolNode state.mayBuyMystic
        "art_forbidden", JsonBuild.boolNode state.artForbidden
        "art_power_discount", JsonBuild.boolNode state.artPowerDiscount
    ]

// ---------------------------------------------------------------------------
// Dark Soul: cult, Rank, Gifts and the marks the Heretic tables leave.
//
// Creation only enters Rank 1 (joining a cult) and moves the Rank for the
// Chosen and Failure events and for the Heretic iconic careers. The Rank
// requirements and benefits, Personal Dark Symmetry, Gift and Endowment
// acquisition, Stigmata, Degeneration and Discovery are campaign bookkeeping:
// the lifepath records them for the sheet and never rolls them.
// ---------------------------------------------------------------------------

type HereticState = {
    cult: string option              // the Patron Dark Apostle
    rank: int                        // 0: not a Heretic yet
    ally: string option
    personalDarkSymmetry: int
    gifts: string list
    endowments: string list
    giftsOwed: int                   // granted, name still to be chosen
    endowmentsOwed: int              // granted, roll still to be made
    stigmata: int
    degeneration: int
    transfiguration: int             // steps towards Transfiguration
    boons: string list
    discoveryBonus: int              // added to the Detection table
    discoveryDice: int               // extra dice rolled for Discovery
    discoveryLowerOfTwo: bool
    freeCareerColumns: bool          // Employment Program
    arrogant: bool                   // careers and iconic cost more
    psychopathy: string option       // Blessed Psychopathy, by Apostle
    blackHunger: int                 // stage of the Black Hunger
    debt: int
    mustServeAsSacristan: bool
}

module HereticState =

    let initial : HereticState = {
        cult = None
        rank = 0
        ally = None
        personalDarkSymmetry = 0
        gifts = []
        endowments = []
        giftsOwed = 0
        endowmentsOwed = 0
        stigmata = 0
        degeneration = 0
        transfiguration = 0
        boons = []
        discoveryBonus = 0
        discoveryDice = 0
        discoveryLowerOfTwo = false
        freeCareerColumns = false
        arrogant = false
        psychopathy = None
        blackHunger = 0
        debt = 0
        mustServeAsSacristan = false
    }

    /// Join a cult: enters Rank 1 (Acolyte).
    let join (apostle: string) (ally: string) (state: HereticState) : HereticState * string list =
        { state with cult = Some apostle; rank = 1; ally = Some ally },
        [ $"Heretic: cult of {apostle}, Rank 1 (Acolyte)" ]

    /// A named Gift is recorded; an unnamed one is owed (name still to be
    /// chosen).
    let gainGift (name: string option) (state: HereticState) : HereticState * string list =
        match name with
        | Some n when n <> "" ->
            { state with gifts = state.gifts @ [ n ] }, [ $"Dark Gift: {n}" ]
        | _ ->
            { state with giftsOwed = state.giftsOwed + 1 },
            [ "Dark Gift granted (name one)" ]

    /// A named Endowment is recorded; an unnamed one is owed (roll still to
    /// be made on the Apostle's table).
    let gainEndowment (kind: string option) (state: HereticState) : HereticState * string list =
        match kind with
        | Some k when k <> "" ->
            { state with endowments = state.endowments @ [ k ] }, [ $"Endowment: {k}" ]
        | _ ->
            { state with endowmentsOwed = state.endowmentsOwed + 1 },
            [ "Endowment granted (roll on the Apostle's table)" ]

    let addBoon (boon: string) (state: HereticState) : HereticState * string list =
        { state with boons = state.boons @ [ boon ] }, [ $"Event boon: {boon}" ]

    /// Strip the newest named Gift (the GM picks one at the table). Returns
    /// the new state, the stripped Gift's name (None if none named), and the
    /// journal line.
    let loseGift (state: HereticState) : HereticState * string option * string list =
        match state.gifts with
        | [] ->
            state, None, [ "Dark Gift stripped: none named" ]
        | _ ->
            let name = List.last state.gifts
            let remaining = state.gifts |> List.take (List.length state.gifts - 1)
            { state with gifts = remaining },
            Some name,
            [ $"Dark Gift stripped: {name}" ]

    /// Gifts and Endowments held without a Stigmata roll: half the Mental
    /// Strength attribute, rounded up, plus the Rank. Takes the attribute
    /// value rather than the whole Character to keep this module independent
    /// of the model.
    let safeLimit (mentalStrength: int) (state: HereticState) : int =
        int (Math.Ceiling(float mentalStrength / 2.0)) + state.rank

    // _export_renames = {"rank": "heretic_rank"}
    let export (state: HereticState) : (string * JsonNode) list = [
        "cult", JsonBuild.optStrNode state.cult
        "heretic_rank", JsonBuild.intNode state.rank
        "ally", JsonBuild.optStrNode state.ally
        "personal_dark_symmetry", JsonBuild.intNode state.personalDarkSymmetry
        "gifts", JsonBuild.strListNode state.gifts
        "endowments", JsonBuild.strListNode state.endowments
        "gifts_owed", JsonBuild.intNode state.giftsOwed
        "endowments_owed", JsonBuild.intNode state.endowmentsOwed
        "stigmata", JsonBuild.intNode state.stigmata
        "degeneration", JsonBuild.intNode state.degeneration
        "transfiguration", JsonBuild.intNode state.transfiguration
        "boons", JsonBuild.strListNode state.boons
        "discovery_bonus", JsonBuild.intNode state.discoveryBonus
        "discovery_dice", JsonBuild.intNode state.discoveryDice
        "discovery_lower_of_two", JsonBuild.boolNode state.discoveryLowerOfTwo
        "free_career_columns", JsonBuild.boolNode state.freeCareerColumns
        "arrogant", JsonBuild.boolNode state.arrogant
        "psychopathy", JsonBuild.optStrNode state.psychopathy
        "black_hunger", JsonBuild.intNode state.blackHunger
        "debt", JsonBuild.intNode state.debt
        "must_serve_as_sacristan", JsonBuild.boolNode state.mustServeAsSacristan
    ]

// ---------------------------------------------------------------------------
// Cartel: property, hired services and the character's own micro-corp.
//
// The chapter's acquisitions are paid for in assets and then cost assets
// every month, so each one is kept with both numbers. Entries are the table
// rows themselves (JsonObject), read with the Tables helpers.
// ---------------------------------------------------------------------------

type CartelState = {
    properties: JsonObject list
    services: JsonObject list
    security: JsonObject list
    microCorp: bool
    assetsSpent: int
}

module CartelState =

    let initial : CartelState = {
        properties = []
        services = []
        security = []
        microCorp = false
        assetsSpent = 0
    }

    let addProperty (entry: JsonObject) (state: CartelState) : CartelState * string list =
        let entryType = Tables.getString "type" entry
        let cost = Tables.getInt "cost" entry
        let maintenance = Tables.getInt "maintenance" entry
        { state with properties = state.properties @ [ entry ] },
        [ $"Cartel property: {entryType} (Cost {cost}, Maintenance {maintenance}/month)" ]

    let addService (entry: JsonObject) (state: CartelState) : CartelState * string list =
        let profession = Tables.getString "profession" entry
        let cost = Tables.getInt "cost" entry
        let maintenance = Tables.getInt "maintenance" entry
        { state with services = state.services @ [ entry ] },
        [ $"Cartel service: {profession} (Cost {cost}, Maintenance {maintenance}/month)" ]

    let addSecurity (entry: JsonObject) (state: CartelState) : CartelState * string list =
        let upgrade = Tables.getString "upgrade" entry
        let cost = Tables.getInt "cost" entry
        let difficulty = JsonBuild.valueText entry.["difficulty"]
        { state with security = state.security @ [ entry ] },
        [ $"Site security: {upgrade} (Cost {cost}, {difficulty} to fit)" ]

    let foundMicroCorp (state: CartelState) : CartelState * string list =
        { state with microCorp = true }, [ "Founded a micro-corp of your own" ]

    /// Rent and retainer Maintenance, payable every month. Site security has
    /// no Maintenance; a missing number reads as 0.
    let monthlyMaintenance (state: CartelState) : int =
        (state.properties @ state.services)
        |> List.sumBy (fun item -> Tables.getInt "maintenance" item)

    // _export_prefix = "cartel_"; _export_extra adds cartel_maintenance
    let export (state: CartelState) : (string * JsonNode) list = [
        "cartel_properties", JsonBuild.objListNode state.properties
        "cartel_services", JsonBuild.objListNode state.services
        "cartel_security", JsonBuild.objListNode state.security
        "cartel_micro_corp", JsonBuild.boolNode state.microCorp
        "cartel_assets_spent", JsonBuild.intNode state.assetsSpent
        "cartel_maintenance", JsonBuild.intNode (monthlyMaintenance state)
    ]

// ---------------------------------------------------------------------------
// Imperial: clan and family, its regiment and the clan's special rules.
// ---------------------------------------------------------------------------

type ImperialState = {
    clan: string option
    family: string option
    coreFamily: bool
    clanRegiment: string option  // clan special forces unit, if any
    criminalRecord: bool         // not the Capitol record: no Fame to lose
    runeMagic: bool              // clan may learn Rune Magic
}

module ImperialState =

    let initial : ImperialState = {
        clan = None
        family = None
        coreFamily = false
        clanRegiment = None
        criminalRecord = false
        runeMagic = false
    }

    let setClan (clan: string) (family: string) (core: bool) (state: ImperialState) : ImperialState * string list =
        let coreNote = if core then " (core family)" else ""
        { state with clan = Some clan; family = Some family; coreFamily = core },
        [ $"Clan {clan}, {family}{coreNote}" ]

    let addCriminalRecord (state: ImperialState) : ImperialState * string list =
        if state.criminalRecord then
            state, []
        else
            { state with criminalRecord = true }, [ "Gained a Criminal Record" ]

    // _export_renames = {"clan": "imperial_clan",
    //                    "criminal_record": "imperial_criminal_record"}
    let export (state: ImperialState) : (string * JsonNode) list = [
        "imperial_clan", JsonBuild.optStrNode state.clan
        "family", JsonBuild.optStrNode state.family
        "core_family", JsonBuild.boolNode state.coreFamily
        "clan_regiment", JsonBuild.optStrNode state.clanRegiment
        "imperial_criminal_record", JsonBuild.boolNode state.criminalRecord
        "rune_magic", JsonBuild.boolNode state.runeMagic
    ]
