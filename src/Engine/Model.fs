namespace MC3.Engine

open System.Text.Json.Nodes

/// <summary>
/// A skill with its training ranks. Expertise and Focus are capped at 3, or
/// at 5 for a Signature Skill.
/// </summary>
type Skill = {
    name: string
    expertise: int
    focus: int
    signature: bool
}

/// <summary>
/// Single source of truth for everything the lifepath builds up. An immutable
/// record: every transformation is a pure function Character -&gt; Character in
/// the Character module below. Core state (attributes, skills, talents, career
/// record) lives here; faction-specific state lives in the faction-state
/// records (see FactionState.fs).
///
/// In the Python original the faction states append their log lines to a
/// journal aliased to this record's background list. Here the state modules
/// return their journal lines and the Character transformations below append
/// them to background, so the sheet shows one timeline.
/// </summary>
type Character = {
    name: string
    lifePoints: int
    pointBuy: bool
    /// The free method: every table result is picked (none rolled, no Life
    /// point costs); only the starting attributes keep their own rules.
    free: bool
    /// The optional rule for the books' career-event conflict: one full
    /// career event per YEAR spent in a career (the rolled 1+1d6 years),
    /// instead of one event per career. Chosen on the starting screen.
    eventPerYear: bool
    chroniclePoints: int
    attributes: Map<string, int>
    skills: Map<string, Skill>
    talents: string list
    languages: string list
    equipment: string list
    assetNotes: string list
    traits: string list
    background: string list
    notes: string list
    earningsRating: int
    socialStatus: string option
    faction: string option
    affiliation: string option
    heritage: string option
    education: string option
    environment: string option
    age: int
    freeCareers: string list
    careers: string list
    /// Career events already had, by event text. A career event never
    /// happens twice in one lifepath; later event rolls reroll duplicates.
    usedCareerEvents: string list
    unemployedPhases: int
    iconicCareer: string option
    relationship: string option
    // faction variants (see the faction source books)
    mishima: MishimaState
    capitol: CapitolState
    bauhaus: BauhausState
    cybertronic: CybertronicState
    whitestar: WhitestarState
    brotherhood: BrotherhoodState
    heretic: HereticState
    cartel: CartelState
    imperial: ImperialState
}

/// Pure reads and transformations on a Character. Transformations return a
/// new Character; none mutate.
module Character =

    let MAX_RANK = 3
    let SIGNATURE_MAX_RANK = 5
    let MAX_SIGNATURE_SKILLS = 3

    /// Render an optional string the way the Python f-strings did (None
    /// becomes "None"), for the log lines that quote a previous status.
    let private pyOpt (value: string option) : string =
        match value with
        | Some s -> s
        | None -> "None"

    /// Append journal lines returned by a faction-state module to background.
    let private appendLines (lines: string list) (c: Character) : Character =
        if List.isEmpty lines then c
        else { c with background = c.background @ lines }

    // ------------------------------------------------------------------
    // Construction
    // ------------------------------------------------------------------

    /// A fresh character. Attributes come from the attributes table.
    let init (lifePoints: int) (pointBuy: bool) (free: bool) (eventPerYear: bool) : Character =
        let attrs =
            Tables.attributes ()
            |> Seq.choose (fun item ->
                match item with
                | :? JsonObject as row ->
                    Some (Tables.getString "name" row, Tables.getInt "value" row)
                | _ -> None)
            |> Map.ofSeq
        {
            name = ""
            lifePoints = lifePoints
            pointBuy = pointBuy
            free = free
            eventPerYear = eventPerYear
            chroniclePoints = 0
            attributes = attrs
            skills = Map.empty
            talents = []
            languages = []
            equipment = []
            assetNotes = []
            traits = []
            background = []
            notes = []
            earningsRating = 0
            socialStatus = None
            faction = None
            affiliation = None
            heritage = None
            education = None
            environment = None
            age = 16
            freeCareers = []
            careers = []
            usedCareerEvents = []
            unemployedPhases = 0
            iconicCareer = None
            relationship = None
            mishima = MishimaState.initial
            capitol = CapitolState.initial
            bauhaus = BauhausState.initial
            cybertronic = CybertronicState.initial
            whitestar = WhitestarState.initial
            brotherhood = BrotherhoodState.initial
            heretic = HereticState.initial
            cartel = CartelState.initial
            imperial = ImperialState.initial
        }

    /// The default fresh character (5 Life points, rolled method).
    let defaultCharacter : Character = init 5 false false false

    // ------------------------------------------------------------------
    // Attributes
    // ------------------------------------------------------------------

    /// Read an attribute. Raises KeyNotFoundException for an unknown name,
    /// mirroring the Python dict access.
    let attr (name: string) (c: Character) : int = c.attributes.[name]

    let raiseAttribute (name: string) (amount: int) (c: Character) : Character =
        if not (Map.containsKey name c.attributes) then
            decisionError $"Unknown attribute: {name}"
        { c with attributes = Map.add name (c.attributes.[name] + amount) c.attributes }

    // ------------------------------------------------------------------
    // Skills
    // ------------------------------------------------------------------

    /// Read a skill. A valid but untrained skill reads as a transient 0/0
    /// Skill: reading never adds an entry. An unknown name is a rule error.
    let skill (name: string) (c: Character) : Skill =
        match Map.tryFind name c.skills with
        | Some s -> s
        | None ->
            if Set.contains name Tables.skillNames then
                { name = name; expertise = 0; focus = 0; signature = false }
            else
                decisionError $"Unknown skill: {name}"

    let private cap (s: Skill) : int =
        if s.signature then SIGNATURE_MAX_RANK else MAX_RANK

    let signatureSkills (c: Character) : Skill list =
        c.skills |> Map.toList |> List.map snd |> List.filter (fun s -> s.signature)

    /// Award ranks of training. The first rank always goes to Expertise;
    /// later ranks go to Expertise or Focus (per assign) up to the caps.
    /// Returns the ranks applied and the new character.
    let trainSkill (name: string) (ranks: int) (assign: string) (c: Character) : int * Character =
        let current = skill name c // validates the name
        let limit = cap current
        let step (state: Skill * int * bool) : Skill * int * bool =
            let s, applied, lost = state
            if lost then state
            elif s.expertise = 0 then { s with expertise = 1 }, applied + 1, false
            elif assign = "F" && s.focus < limit then { s with focus = s.focus + 1 }, applied + 1, false
            elif s.expertise < limit then { s with expertise = s.expertise + 1 }, applied + 1, false
            elif s.focus < limit then { s with focus = s.focus + 1 }, applied + 1, false
            else s, applied, true // rank lost at cap
        let finalSkill, applied, lost =
            [ 1 .. ranks ] |> List.fold (fun state _ -> step state) (current, 0, false)
        let notes =
            if lost then c.notes @ [ $"{name}: training rank lost (at cap)" ]
            else c.notes
        applied, { c with skills = Map.add name finalSkill c.skills; notes = notes }

    /// Increase a skill from Focus 0 to Focus 1 or Expertise 0 to Expertise 1.
    let bumpSkillFromZero (name: string) (target: string) (c: Character) : Character =
        let current = skill name c
        if target = "F" then
            if current.focus <> 0 then decisionError $"{name}: Focus is not 0"
            { c with skills = Map.add name { current with focus = 1 } c.skills }
        else
            if current.expertise <> 0 then decisionError $"{name}: Expertise is not 0"
            { c with skills = Map.add name { current with expertise = 1 } c.skills }

    /// Nominate a Signature Skill: grants a rank and raises the cap to 5.
    let nominateSignature (name: string) (c: Character) : Character =
        let current = skill name c
        if current.signature then decisionError $"{name} is already a Signature Skill"
        if current.expertise < 1 then
            decisionError $"{name} needs at least Expertise 1 to become a Signature Skill"
        if signatureSkills c |> List.length >= MAX_SIGNATURE_SKILLS then
            decisionError "A character may only have three Signature Skills"
        let signed = { c with skills = Map.add name { current with signature = true } c.skills }
        let _, c' = trainSkill name 1 "E" signed
        c'

    // ------------------------------------------------------------------
    // Bookkeeping
    // ------------------------------------------------------------------

    let log (entry: string) (c: Character) : Character =
        { c with background = c.background @ [ entry ] }

    /// Record a career event as had. A career event never happens twice
    /// in one lifepath, so later event rolls reroll an event already in
    /// this list. Replay rebuilds the list by re-running the applies.
    let recordCareerEvent (event: string) (c: Character) : Character =
        if List.contains event c.usedCareerEvents then c
        else { c with usedCareerEvents = c.usedCareerEvents @ [ event ] }

    let earningsFloor (value: int) (c: Character) : Character =
        { c with earningsRating = max c.earningsRating value }

    let addLanguage (lang: string) (c: Character) : Character =
        if List.contains lang c.languages then c
        else { c with languages = c.languages @ [ lang ] }

    let addEquipment (item: string) (c: Character) : Character =
        if System.String.IsNullOrEmpty item || List.contains item c.equipment then c
        else { c with equipment = c.equipment @ [ item ] }

    let addAssets (note: string) (c: Character) : Character =
        { c with assetNotes = c.assetNotes @ [ note ] }

    let addTrait (traitName: string) (c: Character) : Character =
        if System.String.IsNullOrEmpty traitName || List.contains traitName c.traits then c
        else { c with traits = c.traits @ [ traitName ] }

    let spendLp (amount: int) (reason: string) (c: Character) : Character =
        if amount > c.lifePoints then notEnoughLifePoints c.lifePoints reason
        { c with lifePoints = c.lifePoints - amount }

    let adjustEarnings (delta: int) (cap: int option) (c: Character) : Character =
        let value = c.earningsRating + delta
        let capped = match cap with Some cp -> min value cp | None -> value
        { c with earningsRating = max 0 capped }

    let capEarnings (cap: int) (c: Character) : Character =
        if c.earningsRating > cap then { c with earningsRating = cap }
        else c

    // ------------------------------------------------------------------
    // Social status
    // ------------------------------------------------------------------

    /// Imperial clan, recorded by Decision 3.
    let clan (c: Character) : string option = c.imperial.clan

    /// Mishima caste, derived from the social status.
    let caste (c: Character) : string option = Status.casteOf c.socialStatus

    let statusRank (c: Character) : int = Status.rankOf c.faction c.socialStatus

    /// Bauhaus nobility: Nobility or a Noble House status.
    let isNoble (c: Character) : bool = Status.isNoble c.socialStatus

    let setStatus (status: string) (c: Character) : Character =
        let logged =
            if Some status <> c.socialStatus then
                log $"Social status changed: {pyOpt c.socialStatus} -> {status}" c
            else c
        { logged with socialStatus = Some status }

    /// Join an organisation in later life: the Cartel, the Brotherhood.
    let adoptAffiliation (name: string) (c: Character) : Character =
        let logged =
            if Some name <> c.affiliation then log $"Affiliation: {name}" c
            else c
        { logged with affiliation = Some name }

    /// The faction whose event tables this character rolls on: the
    /// affiliation if it has one, else the birth faction.
    let eventFaction (c: Character) : string option =
        match c.affiliation with
        | Some a -> Some a
        | None -> c.faction

    /// Move up/down the Mishima status ladder of the current caste.
    let shiftStatus (steps: int) (c: Character) : Character =
        let ladder = Status.mishimaLadderFor c.socialStatus
        match Status.shifted c.socialStatus ladder steps with
        | None -> c
        | Some newStatus ->
            let logged =
                if Some newStatus <> c.socialStatus then
                    log $"Social status changed: {pyOpt c.socialStatus} -> {newStatus}" c
                else c
            { logged with socialStatus = Some newStatus }

    /// One category down the Bauhaus status ladder (minimum Thrall).
    let demoteStatus (c: Character) : Character =
        match Status.demoted c.socialStatus with
        | Some newStatus -> setStatus newStatus c
        | None -> c

    // ------------------------------------------------------------------
    // Faction-state transitions. Each calls the state module (which returns
    // the journal lines its Python method wrote) and appends them to
    // background.
    // ------------------------------------------------------------------

    // -- Capitol --

    let addFame (delta: int) (c: Character) : Character =
        let state', lines = CapitolState.addFame delta c.capitol
        appendLines lines { c with capitol = state' }

    let gainCriminalRecord (c: Character) : Character =
        let state', lines = CapitolState.gainCriminalRecord c.capitol
        appendLines lines { c with capitol = state' }

    let expungeCriminalRecord (c: Character) : Character =
        let state', lines = CapitolState.expungeCriminalRecord c.capitol
        appendLines lines { c with capitol = state' }

    let addMilitaryYears (years: int) (c: Character) : Character =
        { c with capitol = CapitolState.addMilitaryYears years c.capitol }

    let shiftWounds (row: string) (delta: int) (c: Character) : Character =
        { c with capitol = CapitolState.shiftWounds row delta c.capitol }

    // -- Mishima --

    let addPersecution (reason: string) (c: Character) : Character =
        let state', lines = MishimaState.addPersecution reason c.mishima
        appendLines lines { c with mishima = state' }

    /// Returns whether the check triggers and the new character. An immunity
    /// point is spent (and logged) when one averts the check.
    let checkPersecution (roll: int) (c: Character) : bool * Character =
        let state', triggered, lines = MishimaState.checkPersecution roll c.mishima
        triggered, appendLines lines { c with mishima = state' }

    // -- Whitestar --

    let addCommendations (delta: int) (reason: string) (c: Character) : Character =
        let state', lines = WhitestarState.addCommendations delta reason c.whitestar
        appendLines lines { c with whitestar = state' }

    let gainCriminalRecordWhitestar (c: Character) : Character =
        let state', lines = WhitestarState.gainCriminalRecord c.whitestar
        appendLines lines { c with whitestar = state' }

    /// Record a firing; the career is recorded once but the line is logged
    /// each time. None/empty is ignored.
    let recordFiring (career: string option) (c: Character) : Character =
        let state', lines = WhitestarState.recordFiring career c.whitestar
        appendLines lines { c with whitestar = state' }

    // -- Brotherhood --

    let takeVow (vow: string) (c: Character) : Character =
        let state', lines = BrotherhoodState.takeVow vow c.brotherhood
        appendLines lines { c with brotherhood = state' }

    let chooseAspect (aspect: string) (c: Character) : Character =
        let state', lines = BrotherhoodState.chooseAspect aspect c.brotherhood
        appendLines lines { c with brotherhood = state' }

    // -- Heretic --

    let joinHeretic (apostle: string) (ally: string) (c: Character) : Character =
        let state', lines = HereticState.join apostle ally c.heretic
        appendLines lines { c with heretic = state' }

    let gainGift (name: string option) (c: Character) : Character =
        let state', lines = HereticState.gainGift name c.heretic
        appendLines lines { c with heretic = state' }

    let gainEndowment (kind: string option) (c: Character) : Character =
        let state', lines = HereticState.gainEndowment kind c.heretic
        appendLines lines { c with heretic = state' }

    let addBoon (boon: string) (c: Character) : Character =
        let state', lines = HereticState.addBoon boon c.heretic
        appendLines lines { c with heretic = state' }

    /// Strip the newest named Gift; returns the stripped name and the new character.
    let loseGift (c: Character) : string option * Character =
        let state', name, lines = HereticState.loseGift c.heretic
        name, appendLines lines { c with heretic = state' }

    // -- Cartel --

    let addProperty (entry: JsonObject) (c: Character) : Character =
        let state', lines = CartelState.addProperty entry c.cartel
        appendLines lines { c with cartel = state' }

    let addService (entry: JsonObject) (c: Character) : Character =
        let state', lines = CartelState.addService entry c.cartel
        appendLines lines { c with cartel = state' }

    let addSecurity (entry: JsonObject) (c: Character) : Character =
        let state', lines = CartelState.addSecurity entry c.cartel
        appendLines lines { c with cartel = state' }

    let foundMicroCorp (c: Character) : Character =
        let state', lines = CartelState.foundMicroCorp c.cartel
        appendLines lines { c with cartel = state' }

    // -- Imperial --

    let setClan (clan: string) (family: string) (core: bool) (c: Character) : Character =
        let state', lines = ImperialState.setClan clan family core c.imperial
        appendLines lines { c with imperial = state' }

    let gainCriminalRecordImperial (c: Character) : Character =
        let state', lines = ImperialState.addCriminalRecord c.imperial
        appendLines lines { c with imperial = state' }

    // ------------------------------------------------------------------
    // Serialization
    // ------------------------------------------------------------------

    let private skillsNode (skills: Map<string, Skill>) : JsonNode =
        let obj = JsonObject()
        skills
        |> Map.toList
        |> List.sortBy fst
        |> List.filter (fun (_, s) -> s.expertise <> 0 || s.focus <> 0 || s.signature)
        |> List.iter (fun (n, s) ->
            let so = JsonObject()
            so.["expertise"] <- JsonBuild.intNode s.expertise
            so.["focus"] <- JsonBuild.intNode s.focus
            so.["signature"] <- JsonBuild.boolNode s.signature
            obj.[n] <- so)
        obj :> JsonNode

    /// The character as flat JSON keys: the core fields plus every faction
    /// state's export. A duplicate key is a programming error and is refused
    /// rather than letting one faction overwrite another.
    let toDict (c: Character) : JsonObject =
        let baseFields : (string * JsonNode) list = [
            "name", JsonBuild.strNode c.name
            "life_points", JsonBuild.intNode c.lifePoints
            "free", JsonBuild.boolNode c.free
            "event_per_year", JsonBuild.boolNode c.eventPerYear
            "chronicle_points", JsonBuild.intNode c.chroniclePoints
            "attributes", JsonBuild.intMapNode c.attributes
            "skills", skillsNode c.skills
            "talents", JsonBuild.strListNode c.talents
            "languages", JsonBuild.strListNode c.languages
            "equipment", JsonBuild.strListNode c.equipment
            "asset_notes", JsonBuild.strListNode c.assetNotes
            "traits", JsonBuild.strListNode c.traits
            "background", JsonBuild.strListNode c.background
            "notes", JsonBuild.strListNode c.notes
            "earnings_rating", JsonBuild.intNode c.earningsRating
            "social_status", JsonBuild.optStrNode c.socialStatus
            "faction", JsonBuild.optStrNode c.faction
            "affiliation", JsonBuild.optStrNode c.affiliation
            "heritage", JsonBuild.optStrNode c.heritage
            "education", JsonBuild.optStrNode c.education
            "environment", JsonBuild.optStrNode c.environment
            "age", JsonBuild.intNode c.age
            "free_careers", JsonBuild.strListNode c.freeCareers
            "careers", JsonBuild.strListNode c.careers
            "used_career_events", JsonBuild.strListNode c.usedCareerEvents
            "iconic_career", JsonBuild.optStrNode c.iconicCareer
            "relationship", JsonBuild.optStrNode c.relationship
            "caste", JsonBuild.optStrNode (caste c)
            "clan", JsonBuild.optStrNode (clan c)
        ]
        let stateFields : (string * JsonNode) list =
            [ MishimaState.export c.mishima
              CapitolState.export c.capitol
              BauhausState.export c.bauhaus
              CybertronicState.export c.cybertronic
              WhitestarState.export c.whitestar
              BrotherhoodState.export c.brotherhood
              HereticState.export c.heretic
              CartelState.export c.cartel
              ImperialState.export c.imperial ]
            |> List.concat
        let all = baseFields @ stateFields
        all
        |> List.groupBy fst
        |> List.iter (fun (key, items) ->
            if List.length items > 1 then
                failwith $"duplicate export key '{key}' from the faction states")
        let obj = JsonObject()
        all |> List.iter (fun (key, value) -> obj.[key] <- value)
        obj
