namespace MC3.Engine.Decisions

open System
open System.Text.Json
open System.Text.Json.Nodes
open MC3.Engine

/// <summary>
/// Machine-readable effects ('mech' keys) of the event tables.
///
/// Faction event tables describe their consequences both as text (shown to the
/// player) and as a small JsonObject of machine-readable effects, for example:
///
///     {"fame": 1, "wounds_delta": {"serious": -1}, "status_change": "promote"}
///
/// Random parts (assets_random / assets_dice, age dice) are resolved at roll
/// time by resolveMechRandom and arrive here already resolved, so replaying a
/// recorded event is exact.
///
/// Adding an effect means appending one entry to the effects list; the order of
/// the list is the order the effects are applied in. Each entry is a pair of
/// (active predicate, handler): the predicate reads the mech, the handler is a
/// pure Character -&gt; JsonObject -&gt; Character transformation.
/// </summary>
module EventMech =

    /// An event effect: when it applies (reads the mech), and what it does
    /// (a pure Character transformation parameterised by the mech).
    type Effect = (JsonObject -> bool) * (Character -> JsonObject -> Character)

    // ------------------------------------------------------------------
    // Reading the mech JsonObject
    // ------------------------------------------------------------------

    /// Whether the mech carries the key at all.
    let private hasKey (key: string) (mech: JsonObject) : bool =
        not (isNull (mech.[key]))

    let private tryGetInt (key: string) (mech: JsonObject) : int option =
        match mech.[key] with
        | null -> None
        | :? JsonValue as v ->
            match v.TryGetValue<int>() with
            | true, i -> Some i
            | false, _ -> None
        | _ -> None

    let private tryGetStringList (key: string) (mech: JsonObject) : string list option =
        match mech.[key] with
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
            |> Some
        | _ -> None

    let private tryGetIntList (key: string) (mech: JsonObject) : int list option =
        match mech.[key] with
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
            |> Some
        | _ -> None

    /// Python truthiness of a JSON value: null/false/0/""/empty array/empty
    /// object are falsy; everything else is truthy.
    let private jsonTruthy (node: JsonNode) : bool =
        match node with
        | null -> false
        | :? JsonValue as v ->
            match v.GetValueKind() with
            | JsonValueKind.True -> true
            | JsonValueKind.False -> false
            | JsonValueKind.Null -> false
            | JsonValueKind.Number ->
                match v.TryGetValue<int>() with
                | true, i -> i <> 0
                | false, _ ->
                    match v.TryGetValue<double>() with
                    | true, d -> d <> 0.0
                    | false, _ -> true
            | JsonValueKind.String ->
                match v.TryGetValue<string>() with
                | true, s -> s <> ""
                | false, _ -> true
            | _ -> true
        | :? JsonArray as arr -> arr.Count > 0
        | :? JsonObject as obj -> obj.Count > 0
        | _ -> false

    // ------------------------------------------------------------------
    // Active predicates
    // ------------------------------------------------------------------

    /// The effect applies when any of these keys is in the mech.
    let private present (keys: string list) (mech: JsonObject) : bool =
        keys |> List.exists (fun k -> hasKey k mech)

    /// The effect applies when any of these keys has a non-empty value.
    let private truthy (keys: string list) (mech: JsonObject) : bool =
        keys |> List.exists (fun k -> jsonTruthy (mech.[k]))

    /// Format an int the way Python's f"{n:+d}" did: always signed.
    let private signed (i: int) : string =
        if i >= 0 then $"+{i}" else string i

    // ------------------------------------------------------------------
    // The Heretic Rank rule lives in Heretic.fs, which is compiled after this
    // file (heretic.py imports apply_event_mech at top level, so the reverse
    // import is function-level in Python). F# breaks the cycle with this
    // late-bound hook: Heretic.fs calls registerHereticPromote from a
    // top-level 'do' binding, which runs when the Heretic module is first
    // used — before any Heretic event is applied.
    // ------------------------------------------------------------------
    let mutable private hereticPromote : (Character -> int -> Character) option = None

    /// Called by Heretic.fs to provide the Rank promotion rule (heretic.py:
    /// promote). Not a domain transformation; a one-time registration.
    let registerHereticPromote (f: Character -> int -> Character) : unit =
        hereticPromote <- Some f

    /// The cult row of the character's Patron Dark Apostle, if any. This is a
    /// plain table lookup (heretic.py: cult_of_character), so it needs no hook.
    let private cultOfCharacter (c: Character) : JsonObject option =
        match c.heretic.cult with
        | None -> None
        | Some apostle ->
            Tables.hereticCults ()
            |> Seq.tryPick (fun item ->
                match item with
                | :? JsonObject as row when Tables.getString "apostle" row = apostle -> Some row
                | _ -> None)

    // ------------------------------------------------------------------
    // Effect handlers
    // ------------------------------------------------------------------

    let private lifePoints (c: Character) (mech: JsonObject) : Character =
        let lp = Tables.getInt "lp" mech
        Character.log $"Event grants {lp} Life point(s)" { c with lifePoints = c.lifePoints + lp }

    let private earnings (c: Character) (mech: JsonObject) : Character =
        if hasKey "earnings" mech then
            let delta = Tables.getInt "earnings" mech
            let cap = tryGetInt "earnings_cap" mech
            Character.log $"Event changes Earnings Rating by {signed delta}"
                (Character.adjustEarnings delta cap c)
        elif (tryGetInt "earnings_cap" mech).IsSome then
            Character.capEarnings (tryGetInt "earnings_cap" mech).Value c
        else c

    let private fame (c: Character) (mech: JsonObject) : Character =
        Character.addFame (Tables.getInt "fame" mech) c

    let private criminalRecord (c: Character) (_: JsonObject) : Character =
        Character.gainCriminalRecord c

    let private corruptionSoak (c: Character) (mech: JsonObject) : Character =
        let delta = Tables.getInt "corruption_soak" mech
        Character.log $"Corruption Soak {signed delta}"
            { c with capitol = { c.capitol with corruptionSoakDelta = c.capitol.corruptionSoakDelta + delta } }

    let private woundsDelta (c: Character) (mech: JsonObject) : Character =
        match mech.["wounds_delta"] with
        | :? JsonObject as wd ->
            let c' =
                (c, wd)
                ||> Seq.fold (fun c' kvp ->
                    let delta =
                        match kvp.Value with
                        | :? JsonValue as v ->
                            match v.TryGetValue<int>() with
                            | true, i -> i
                            | false, _ -> 0
                        | _ -> 0
                    Character.shiftWounds kvp.Key delta c')
            let repr =
                wd
                |> Seq.map (fun kvp ->
                    let delta =
                        match kvp.Value with
                        | :? JsonValue as v ->
                            match v.TryGetValue<int>() with
                            | true, i -> i
                            | false, _ -> 0
                        | _ -> 0
                    $"'{kvp.Key}': {delta}")
                |> String.concat ", "
            Character.log $"Wound boxes changed: {{{repr}}}" c'
        | _ -> c

    // -- status changes (the STATUS_CHANGES table) --

    let private statusFacelessOrRonin (c: Character) : Character =
        let status =
            if Character.caste c = Some "commoner" then "Commoner: Faceless"
            else "Samurai: Ronin/Life"
        Character.setStatus status c

    let private statusPromoteCareer (c: Character) : Character =
        if Character.caste c = Some "commoner" then
            Character.setStatus "Samurai: Ronin/Life" c
        else
            Character.shiftStatus 1 c

    let private statusDisgrace (c: Character) : Character =
        if Character.isNoble c then
            Character.log "Disgraced: stripped of noble status" (Character.setStatus "Commoner" c)
        else c

    let private statusChange (c: Character) (mech: JsonObject) : Character =
        match Tables.getString "status_change" mech with
        | "faceless_or_ronin" -> statusFacelessOrRonin c
        | "demote" -> Character.shiftStatus (-1) c
        | "promote" -> Character.shiftStatus 1 c
        | "promote_career" -> statusPromoteCareer c
        | "disgrace" -> statusDisgrace c
        | "bauhaus_demote" -> Character.demoteStatus c
        | _ -> c

    // -- Mishima --

    let private persecuted (c: Character) (_: JsonObject) : Character =
        Character.addPersecution "The event marks you as persecuted" c

    let private persecutionImmune (c: Character) (mech: JsonObject) : Character =
        let delta = Tables.getInt "persecution_immune" mech
        Character.log "Gained immunity to the next Persecution check"
            { c with mishima = { c.mishima with persecutionImmunity = c.mishima.persecutionImmunity + delta } }

    let private freeCareer (c: Character) (mech: JsonObject) : Character =
        let career = Tables.getString "free_career" mech
        Character.log $"Event grants a free career: {career}"
            { c with freeCareers = c.freeCareers @ [ career ] }

    let private extraMentalWound (c: Character) (mech: JsonObject) : Character =
        let delta = Tables.getInt "extra_mental_wound" mech
        { c with mishima = { c.mishima with bonusMentalWounds = c.mishima.bonusMentalWounds + delta } }

    let private woundsRowShift (c: Character) (mech: JsonObject) : Character =
        let delta = Tables.getInt "wounds_row_shift" mech
        { c with mishima = { c.mishima with woundsRowShift = c.mishima.woundsRowShift + delta } }

    let private schoolStudent (c: Character) (_: JsonObject) : Character =
        if c.mishima.martialArtsSchool.IsNone then
            { c with mishima = { c.mishima with martialArtsSchool = Some "Martial arts school (unspecified)" } }
        else c

    let private findMasterRerolls (c: Character) (mech: JsonObject) : Character =
        let delta = Tables.getInt "find_master_rerolls" mech
        { c with mishima = { c.mishima with findMasterRerolls = c.mishima.findMasterRerolls + delta } }

    let private findMasterSuccess (c: Character) (_: JsonObject) : Character =
        Character.log "Found a master for your martial arts training"
            { c with mishima = { c.mishima with findMasterSuccess = true } }

    let private kiNegative (c: Character) (_: JsonObject) : Character =
        { c with mishima = { c.mishima with kiNegative = true } }

    let private dishonoured (c: Character) (_: JsonObject) : Character =
        match List.tryLast c.careers with
        | None -> c
        | Some career ->
            if List.contains career c.mishima.dishonouredCareers then c
            else
                Character.log $"Dishonoured from {career}: re-entering costs 2 LP and 1 Earnings Rating"
                    { c with mishima = { c.mishima with dishonouredCareers = c.mishima.dishonouredCareers @ [ career ] } }

    // -- general --

    let private traitEffect (c: Character) (mech: JsonObject) : Character =
        Character.addTrait (Tables.getString "trait" mech) c

    // -- Bauhaus --

    let private promotion (c: Character) (mech: JsonObject) : Character =
        let delta = Tables.getInt "promotion" mech
        let promotions = max 0 (c.bauhaus.promotions + delta)
        let sign = if delta > 0 then "+" else ""
        Character.log $"Promotions {sign}{delta} (now {promotions})"
            { c with bauhaus = { c.bauhaus with promotions = promotions } }

    let private fired (c: Character) (_: JsonObject) : Character =
        match List.tryLast c.careers with
        | None -> c
        | Some career ->
            let c' =
                if List.contains career c.bauhaus.firedCareers then c
                else { c with bauhaus = { c.bauhaus with firedCareers = c.bauhaus.firedCareers @ [ career ] } }
            Character.log $"Fired from {career}: may not continue in it" c'

    let private reserves (c: Character) (mech: JsonObject) : Character =
        let r = Tables.getString "reserves" mech
        Character.log $"Entered the Reserves ({r})"
            { c with bauhaus = { c.bauhaus with reserves = Some r } }

    // -- assets and equipment --

    let private assets (c: Character) (mech: JsonObject) : Character =
        let count = Tables.getInt "assets" mech
        [ 1 .. count ] |> List.fold (fun c' _ -> Character.addAssets "Event assets" c') c

    let private equipment (c: Character) (mech: JsonObject) : Character =
        let items =
            match mech.["equipment"] with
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
            | :? JsonValue as v ->
                match v.TryGetValue<string>() with
                | true, s -> [ s ]
                | false, _ -> []
            | _ -> []
        (c, items) ||> List.fold (fun c' item -> Character.addEquipment item c')

    // -- Whitestar --

    let private fcc (c: Character) (mech: JsonObject) : Character =
        Character.addCommendations (Tables.getInt "fcc" mech) "" c

    let private chroniclePoints (c: Character) (mech: JsonObject) : Character =
        let delta = Tables.getInt "chronicle_points" mech
        let total = c.chroniclePoints + delta
        Character.log $"Chronicle points {signed delta} (now {total})" { c with chroniclePoints = total }

    let private whitestarCriminalRecord (c: Character) (_: JsonObject) : Character =
        Character.gainCriminalRecordWhitestar c

    let private whitestarFired (c: Character) (_: JsonObject) : Character =
        Character.recordFiring (List.tryLast c.careers) c

    // -- Brotherhood --

    let private sect (c: Character) (mech: JsonObject) : Character =
        let s = Tables.getString "sect" mech
        Character.log $"Brotherhood Directorate: {s}"
            { c with brotherhood = { c.brotherhood with sect = Some s } }

    let private artAvailable (c: Character) (_: JsonObject) : Character =
        Character.log "May now purchase the Mystic talent, counted as a Mysticism talent for all purposes"
            { c with brotherhood = { c.brotherhood with mayBuyMystic = true } }

    let private artAspect (c: Character) (_: JsonObject) : Character =
        Character.log "Choose a single Aspect of the Art: talents and powers from any other Aspect are out of reach from now on"
            { c with brotherhood = { c.brotherhood with aspectLocked = true } }

    let private artForbidden (c: Character) (_: JsonObject) : Character =
        let talents' = c.talents |> List.filter (fun t -> t <> "Mystic")
        Character.log "Art-Resistant: the Mystic talent is lost and no Art power may ever be learned"
            { c with brotherhood = { c.brotherhood with artForbidden = true; mayBuyMystic = false }
                     talents = talents' }

    let private artPowerDiscount (c: Character) (_: JsonObject) : Character =
        Character.log "An Art power costs 50 experience less, to a minimum of 100"
            { c with brotherhood = { c.brotherhood with artPowerDiscount = true } }

    /// Basic Corruption Soak (core book p. 151); the Book of Law makes it three.
    let BASE_CORRUPTION_SOAK = 2

    let private corruptionSoakSet (c: Character) (mech: JsonObject) : Character =
        let soak = Tables.getInt "corruption_soak_set" mech
        Character.log $"Corruption Soak is now {soak}"
            { c with capitol = { c.capitol with corruptionSoakDelta = soak - BASE_CORRUPTION_SOAK } }

    // ------------------------------------------------------------------
    // Heretic events (the Dark Soul book)
    // ------------------------------------------------------------------

    /// Heretic event counters: mech key -> (log name, field update). The log
    /// name is the HereticState field with underscores replaced by spaces,
    /// as the Python f-string rendered it.
    let private hereticCounterDefs : (string * string * (int -> HereticState -> HereticState)) list = [
        "heretic_gift", "gifts owed", fun d s -> { s with giftsOwed = s.giftsOwed + d }
        "heretic_endowment", "endowments owed", fun d s -> { s with endowmentsOwed = s.endowmentsOwed + d }
        "heretic_stigmata", "stigmata", fun d s -> { s with stigmata = s.stigmata + d }
        "heretic_degeneration", "degeneration", fun d s -> { s with degeneration = s.degeneration + d }
        "heretic_transfiguration", "transfiguration", fun d s -> { s with transfiguration = s.transfiguration + d }
        "heretic_discovery_bonus", "discovery bonus", fun d s -> { s with discoveryBonus = s.discoveryBonus + d }
        "heretic_discovery_dice", "discovery dice", fun d s -> { s with discoveryDice = s.discoveryDice + d }
        "heretic_black_hunger", "black hunger", fun d s -> { s with blackHunger = s.blackHunger + d }
        "heretic_debt", "debt", fun d s -> { s with debt = s.debt + d }
    ]

    let private hereticCounters (c: Character) (mech: JsonObject) : Character =
        (c, hereticCounterDefs)
        ||> List.fold (fun c (key, logName, update) ->
            match tryGetInt key mech with
            | Some delta when delta <> 0 ->
                Character.log $"Heretic: {logName} {signed delta}" { c with heretic = update delta c.heretic }
            | _ -> c)

    let private hereticBoon (c: Character) (mech: JsonObject) : Character =
        Character.addBoon (Tables.getString "heretic_boon" mech) c

    let private hereticFreeColumns (c: Character) (_: JsonObject) : Character =
        Character.log "Heretic: Primary Career picks from Column A or B are free"
            { c with heretic = { c.heretic with freeCareerColumns = true } }

    let private hereticDiscoveryLower (c: Character) (_: JsonObject) : Character =
        Character.log "Heretic: roll twice on the Discovery Table, keep the lower"
            { c with heretic = { c.heretic with discoveryLowerOfTwo = true } }

    let private hereticContact (c: Character) (mech: JsonObject) : Character =
        let contact = Tables.getString "heretic_contact" mech
        Character.log $"Corporate contact: {contact}" (Character.addTrait $"Corporate contact ({contact})" c)

    let private hereticArrogant (c: Character) (_: JsonObject) : Character =
        Character.log "Heretic: Arrogant — careers cost one Life point more, iconic careers are one step harder"
            { c with heretic = { c.heretic with arrogant = true } }

    let private hereticPsychopathy (c: Character) (_: JsonObject) : Character =
        let text =
            match cultOfCharacter c with
            | Some cult -> Tables.getString "psychopathy" cult
            | None -> "Blessed Psychopathy (the GM picks one)"
        Character.log $"Blessed Psychopathy: {text}"
            { c with heretic = { c.heretic with psychopathy = Some text } }

    let private hereticRank (c: Character) (mech: JsonObject) : Character =
        let steps = Tables.getInt "heretic_rank" mech
        match hereticPromote with
        | Some promote -> promote c steps
        | None -> c // Heretic.fs has not registered its Rank rule; leave the Rank unchanged

    let private hereticGiftLost (c: Character) (_: JsonObject) : Character =
        let name, c' = Character.loseGift c
        let text = match name with Some n -> n | None -> "owed"
        Character.log $"Punishment: the Dark Gift {text} is stripped" c'

    // ------------------------------------------------------------------
    // Imperial events
    // ------------------------------------------------------------------

    /// Imperial Social Standing: the clan family's rating, 0 to 6.
    let private imperialStanding (c: Character) (mech: JsonObject) : Character =
        match mech.["imperial_standing"] with
        | :? JsonObject as change ->
            let rank =
                match tryGetInt "set" change with
                | Some r -> r
                | None ->
                    let delta = tryGetInt "delta" change |> Option.defaultValue 0
                    let minimum =
                        match tryGetInt "core_min" change with
                        | Some coreMin when c.imperial.coreFamily -> coreMin
                        | _ -> tryGetInt "min" change |> Option.defaultValue 0
                    max (Character.statusRank c + delta) minimum
            Character.setStatus $"Social Standing {max 0 (min 6 rank)}" c
        | _ -> c

    /// Switched at Birth: swap the clan's core and affiliated families.
    let private imperialSwitchedAtBirth (c: Character) (_: JsonObject) : Character =
        match Tables.imperialClan c.imperial.clan with
        | None -> c
        | Some entry ->
            match entry.["family_table"] with
            | :? JsonArray as rows ->
                let rowList =
                    rows
                    |> Seq.choose (fun item -> match item with :? JsonObject as o -> Some o | _ -> None)
                    |> Seq.toList
                let isCore (r: JsonObject) : bool =
                    match r.["core"] with
                    | :? JsonValue as v ->
                        match v.TryGetValue<bool>() with
                        | true, b -> b
                        | false, _ -> false
                    | _ -> false
                let core = rowList |> List.tryFind isCore
                let affiliated = rowList |> List.tryFind (fun r -> not (isCore r))
                let row = if c.imperial.coreFamily then affiliated else core
                match row with
                | None -> c
                | Some r ->
                    let family = Tables.getString "family" r
                    let standing = Tables.getInt "standing" r
                    let earnings = Tables.getInt "earnings" r
                    let c1 = { c with imperial = { c.imperial with family = Some family; coreFamily = isCore r } }
                    let c2 = Character.setStatus $"Social Standing {standing}" c1
                    let c3 = { c2 with earningsRating = earnings }
                    Character.log $"Switched at Birth: raised as {family} (Social Standing {standing}, Earnings Rating {earnings})" c3
            | _ -> c

    /// An Imperial Criminal Record (core book p.49): no Fame to lose.
    let private imperialCriminalRecord (c: Character) (_: JsonObject) : Character =
        Character.log "Gained a Criminal Record (core book p.49)" (Character.gainCriminalRecordImperial c)

    // ------------------------------------------------------------------
    // Every event effect, in the order the events list them
    // ------------------------------------------------------------------

    let private hereticCounterKeys = hereticCounterDefs |> List.map (fun (key, _, _) -> key)

    let private effects : Effect list = [
        (truthy ["lp"], lifePoints)
        (present ["earnings"; "earnings_cap"], earnings)
        (present ["fame"], fame)
        (truthy ["criminal_record"], criminalRecord)
        (truthy ["corruption_soak"], corruptionSoak)
        (truthy ["wounds_delta"], woundsDelta)
        (truthy ["status_change"], statusChange)
        (truthy ["persecuted"], persecuted)
        (truthy ["persecution_immune"], persecutionImmune)
        (truthy ["free_career"], freeCareer)
        (truthy ["extra_mental_wound"], extraMentalWound)
        (truthy ["wounds_row_shift"], woundsRowShift)
        (truthy ["school_student"], schoolStudent)
        (truthy ["find_master_rerolls"], findMasterRerolls)
        (truthy ["find_master_success"], findMasterSuccess)
        (truthy ["ki_negative"], kiNegative)
        (truthy ["dishonoured"], dishonoured)
        (truthy ["trait"], traitEffect)
        (truthy ["promotion"], promotion)
        (truthy ["fired"], fired)
        (truthy ["reserves"], reserves)
        (truthy ["assets"], assets)
        (truthy ["equipment"], equipment)
        (truthy ["fcc"], fcc)
        (truthy ["chronicle_points"], chroniclePoints)
        (truthy ["whitestar_criminal_record"], whitestarCriminalRecord)
        (truthy ["whitestar_fired"], whitestarFired)
        (truthy ["sect"], sect)
        (truthy ["art"], artAvailable)
        (truthy ["art_aspect"], artAspect)
        (truthy ["art_forbidden"], artForbidden)
        (truthy ["art_power_discount"], artPowerDiscount)
        (truthy ["corruption_soak_set"], corruptionSoakSet)
        (truthy hereticCounterKeys, hereticCounters)
        (truthy ["heretic_boon"], hereticBoon)
        (truthy ["heretic_free_columns"], hereticFreeColumns)
        (truthy ["heretic_discovery_lower"], hereticDiscoveryLower)
        (truthy ["heretic_contact"], hereticContact)
        (truthy ["heretic_arrogant"], hereticArrogant)
        (truthy ["heretic_psychopathy"], hereticPsychopathy)
        (truthy ["heretic_rank"], hereticRank)
        (truthy ["heretic_gift_lost"], hereticGiftLost)
        (truthy ["imperial_standing"], imperialStanding)
        (truthy ["imperial_switched_at_birth"], imperialSwitchedAtBirth)
        (truthy ["imperial_criminal_record"], imperialCriminalRecord)
    ]

    // ------------------------------------------------------------------
    // Public API
    // ------------------------------------------------------------------

    /// Apply an event's machine-readable effects. Pure: returns a new Character.
    let applyEventMech (c: Character) (mech: JsonObject) : Character =
        if isNull mech || mech.Count = 0 then c
        else
            (c, effects)
            ||> List.fold (fun c (active, handler) ->
                if active mech then handler c mech else c)

    /// Pre-resolve random mech parts at roll time; the resolved values are
    /// stored in the decision result so replay stays deterministic.
    ///
    /// Returns a fresh mech JsonObject (the input mech is a shared table row
    /// and is never mutated). The age in years is accumulated into `resolved`,
    /// the decision-result builder, which is intentionally updated in place
    /// (it is a transient builder, not a domain type).
    let resolveMechRandom (rng: Random) (mech: JsonObject) (resolved: JsonObject) : JsonObject =
        let newMech = JsonObject()
        for kvp in mech do
            newMech.[kvp.Key] <- if isNull kvp.Value then null else kvp.Value.DeepClone()
        let mutable ageYears = tryGetInt "age_years" resolved |> Option.defaultValue 0
        let mutable ageTouched = false
        // a pick from a list of options (asset counts, so int options)
        match tryGetIntList "assets_random" mech with
        | Some options ->
            newMech.Remove("assets_random") |> ignore
            newMech.["assets"] <- JsonBuild.intNode (Dice.pick rng options)
        | None -> ()
        // a number of asset dice
        match tryGetInt "assets_dice" mech with
        | Some count ->
            newMech.Remove("assets_dice") |> ignore
            let rolled = [ 1 .. count ] |> List.sumBy (fun _ -> Dice.d6 rng)
            let existing = tryGetInt "assets" newMech |> Option.defaultValue 0
            newMech.["assets"] <- JsonBuild.intNode (existing + rolled)
        | None -> ()
        // flat years added to the character's age
        match tryGetInt "age_flat" mech with
        | Some flat when flat <> 0 ->
            ageYears <- ageYears + flat
            ageTouched <- true
        | _ -> ()
        // extra age dice
        match tryGetInt "age_extra_dice" mech with
        | Some count when count <> 0 ->
            ageYears <- ageYears + ([ 1 .. count ] |> List.sumBy (fun _ -> Dice.d6 rng))
            ageTouched <- true
        | _ -> ()
        // "1d6-2 years (minimum of one) instead of the normal amount"
        match tryGetInt "age_years_reduce" mech with
        | Some reduceBy ->
            newMech.Remove("age_years_reduce") |> ignore
            ageYears <- max 1 (Dice.d6 rng - reduceBy)
            ageTouched <- true
        | None -> ()
        // a 1d6 Directorate table, resolved now so replay is exact
        match tryGetStringList "sect_random" mech with
        | Some options ->
            newMech.Remove("sect_random") |> ignore
            newMech.["sect"] <- JsonBuild.strNode (Dice.pick rng options)
        | None -> ()
        if ageTouched then
            resolved.["age_years"] <- JsonBuild.intNode ageYears
        newMech

    /// Mishima persecution rule: on an event-table roll, d20 &lt;= 5 means the
    /// character gains a samurai enemy and must hide (one-shot immunity from
    /// event 36). The d20 is rolled at roll time and stored in the result so
    /// replay stays deterministic.
    let applyPersecution (c: Character) (result: JsonObject) (rollKey: string) : Character =
        if c.faction <> Some "Mishima" then c
        else
            match tryGetInt rollKey result with
            | None -> c
            | Some roll ->
                let triggered, c' = Character.checkPersecution roll c
                if triggered then
                    let eventRoll =
                        match tryGetInt "adolescent_roll" result with
                        | Some r -> Some r
                        | None -> tryGetInt "event_roll" result
                    let eventRollText =
                        eventRoll |> Option.map string |> Option.defaultValue "None"
                    Character.addPersecution
                        $"Event roll {eventRollText}: hunted by a samurai enemy (d20 <= 5); hide your true nature"
                        c'
                else c'
