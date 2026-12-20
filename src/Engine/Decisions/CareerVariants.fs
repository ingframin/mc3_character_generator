namespace MC3.Engine.Decisions

open System
open System.Text.Json.Nodes
open MC3.Engine

/// <summary>
/// Faction sub-career resolution for a rolled primary career.
/// (Port of career_variants.py.)
///
/// Mishima swaps in caste-dependent career blocks; Capitol and Bauhaus roll
/// the 1d6 sub-career table for expanded careers; Bauhaus also has an
/// Unemployment Table; Imperial expands Military and Academic the same way;
/// Whitestar resolves its own sub-tables against the core book; a Brother's
/// chapter substitutes its own careers. Random parts are rolled here (against
/// ctx.rng) and stored in `resolved` so replay stays deterministic.
///
/// `resolved` is the roll-time result builder (a fresh JsonObject); the
/// handlers update it in place, the way the Python dict was updated.
/// </summary>
module CareerVariants =

    /// The core-book career a Whitestar sub-table points at: the Whitestar
    /// columns carry the Federation's own career names, not the core ones.
    let private coreCareer (name: string) : JsonObject =
        let wanted = name.ToLowerInvariant()
        CareerTables.COLUMNS
        |> List.tryPick (fun column ->
            Tables.careerTable None column
            |> Seq.tryPick (fun item ->
                match item with
                | :? JsonObject as row ->
                    if (Tables.getString "career" row).ToLowerInvariant() = wanted then Some row
                    else None
                | _ -> None))
        |> Option.defaultWith (fun () -> decisionError $"No core career named {name}")

    /// Sub-career blocks; a "core" entry is filled in from the core table.
    let private whitestarBlocks (variants: JsonObject) : JsonObject =
        let blocks = JsonObject()
        for kvp in variants do
            let node =
                match kvp.Value with
                | :? JsonValue as v ->
                    match v.TryGetValue<string>() with
                    | true, "core" -> (coreCareer kvp.Key).DeepClone()
                    | _ -> v.DeepClone()
                | null -> null
                | other -> other.DeepClone()
            blocks.[kvp.Key] <- node
        blocks

    // ------------------------------------------------------------------
    // The faction handlers
    // ------------------------------------------------------------------

    let private mishima (character: Character) (resolved: JsonObject) : unit =
        let variants = Tables.careerVariantsMishima ()
        match CareerTables.tryGetString "career" resolved with
        | None -> ()
        | Some careerName ->
            match CareerTables.matchCareerKey (CareerTables.variantKeys variants) careerName with
            | None -> ()
            | Some key ->
                match variants.[key] with
                | :? JsonObject as casteBlocks ->
                    match Character.caste character with
                    | Some caste ->
                        match casteBlocks.[caste] with
                        | :? JsonObject as v ->
                            resolved.["data"] <- CareerTables.copyWithCareer v careerName
                            resolved.["variant"] <-
                                v.["variant"] |> Option.ofObj
                                |> Option.map (fun n -> n.DeepClone()) |> Option.toObj
                        | _ -> ()
                    | None -> ()
                | _ -> ()

    let private capitol (rng: Random) (resolved: JsonObject) : unit =
        let variants = Tables.careerVariantsCapitol ()
        match CareerTables.tryGetString "career" resolved with
        | None -> ()
        | Some careerName ->
            match CareerTables.matchCareerKey (CareerTables.variantKeys variants) careerName with
            | None -> ()
            | Some key ->
                match variants.[key] with
                | :? JsonObject as entry ->
                    let subRoll = Dice.d6 rng
                    let srow = CareerTables.rollInTable (CareerTables.getArray "table" entry) subRoll
                    resolved.["sub_variants"] <- (CareerTables.getObject "variants" entry).DeepClone()
                    resolved.["sub_roll"] <- JsonBuild.intNode subRoll
                    resolved.["sub_name"] <- JsonBuild.strNode (Tables.getString "variant" srow)
                    resolved.["variant_fame"] <- JsonBuild.intNode (Tables.getInt "fame" entry)
                | _ -> ()

    let private bauhaus (rng: Random) (character: Character) (resolved: JsonObject) : unit =
        let career = CareerTables.tryGetString "career" resolved
        if career = Some "Unemployed" && character.socialStatus <> Some "Thrall" then
            // Bauhaus Unemployment Table replaces the normal Unemployed career
            let u = Tables.unemploymentBauhaus ()
            let uroll = Dice.d6 rng
            let urow = CareerTables.rollInTable (CareerTables.getArray "table" u) uroll
            resolved.["unemployment_roll"] <- JsonBuild.intNode uroll
            resolved.["unemployment"] <- JsonBuild.strNode (Tables.getString "career" urow)
            resolved.["unemployment_variants"] <- (CareerTables.getObject "variants" u).DeepClone()
            resolved.["age_years"] <- JsonBuild.intNode 2 // unemployment adds only 2 years
        else
            let variants = Tables.careerVariantsBauhaus ()
            match career with
            | None -> ()
            | Some careerName ->
                match CareerTables.matchCareerKey (CareerTables.variantKeys variants) careerName with
                | None -> ()
                | Some key ->
                    match variants.[key] with
                    | :? JsonObject as entry ->
                        let subRoll = Dice.d6 rng
                        let srow = CareerTables.rollInTable (CareerTables.getArray "table" entry) subRoll
                        resolved.["sub_variants"] <- (CareerTables.getObject "variants" entry).DeepClone()
                        resolved.["sub_roll"] <- JsonBuild.intNode subRoll
                        resolved.["sub_name"] <- JsonBuild.strNode (Tables.getString "variant" srow)
                        let officerRule =
                            CareerTables.tryGetBool "officer_rule" entry |> Option.defaultValue false
                        resolved.["officer_rule"] <- JsonBuild.boolNode officerRule
                    | _ -> ()

    let private whitestar (rng: Random) (resolved: JsonObject) : unit =
        // a Whitestar row may name the core-book career it replaces
        match CareerTables.tryGetObject "data" resolved with
        | Some row ->
            match CareerTables.tryGetString "core" row with
            | Some coreName ->
                let core = coreCareer coreName
                resolved.["data"] <- CareerTables.copyWithCareer core (Tables.getString "career" row)
            | None -> ()
        | None -> ()
        match CareerTables.tryGetString "career" resolved with
        | None -> ()
        | Some careerName ->
            let variants = Tables.careerVariantsWhitestar ()
            match CareerTables.matchCareerKey (CareerTables.variantKeys variants) careerName with
            | None -> ()
            | Some key ->
                match variants.[key] with
                | :? JsonObject as entry ->
                    let subRoll = Dice.d6 rng
                    let srow = CareerTables.rollInTable (CareerTables.getArray "table" entry) subRoll
                    let blocks = whitestarBlocks (CareerTables.getObject "variants" entry)
                    resolved.["sub_variants"] <- blocks
                    resolved.["sub_roll"] <- JsonBuild.intNode subRoll
                    let subName = Tables.getString "variant" srow
                    resolved.["sub_name"] <- JsonBuild.strNode subName
                    let officerRule =
                        CareerTables.tryGetBool "officer_rule" entry |> Option.defaultValue false
                    resolved.["officer_rule"] <- JsonBuild.boolNode officerRule
                    // the family heading carries no stat block of its own
                    match blocks.[subName] with
                    | :? JsonObject as block ->
                        resolved.["data"] <- CareerTables.copyWithCareer block careerName
                    | _ -> ()
                | _ -> ()

    /// A career column A roll that is not the forbidden career.
    let private rerollCareer (rng: Random) (character: Character) (career: string) : JsonObject =
        let mutable rerolled = CareerTables.rollColumn rng "A" character.faction
        let mutable i = 1
        while i < 20 && (Tables.getString "career" rerolled) = career do
            rerolled <- CareerTables.rollColumn rng "A" character.faction
            i <- i + 1
        rerolled

    /// A Brother's primary careers: the chapter's substitution table replaces
    /// the rolled core career (Disciple for Unemployed, a d6 table for the
    /// expanded careers, Paladin for Police), Criminal is forbidden, and
    /// Mystic-talent characters may also take the Mystic-only careers.
    let private brotherhood (rng: Random) (character: Character) (resolved: JsonObject) : unit =
        let variants = Tables.careerVariantsBrotherhood ()
        let substitution = CareerTables.getObject "substitutions" variants
        let blocks = CareerTables.getObject "careers" variants
        match CareerTables.tryGetString "career" resolved with
        | None -> ()
        | Some careerName ->
            let mutable entry =
                match CareerTables.matchCareerKey (CareerTables.variantKeys substitution) careerName with
                | Some k ->
                    match substitution.[k] with
                    | :? JsonObject as e -> e
                    | _ -> JsonObject()
                | None -> JsonObject()
            let forbidden =
                CareerTables.tryGetBool "forbidden" entry |> Option.defaultValue false
            if forbidden then
                let rerolled = rerollCareer rng character careerName
                for kvp in rerolled do
                    resolved.[kvp.Key] <- if isNull kvp.Value then null else kvp.Value.DeepClone()
                let msg = $"{careerName} is forbidden to a Brotherhood character"
                resolved.["brotherhood_reroll"] <- JsonBuild.strNode msg
                let newCareer = Tables.getString "career" resolved
                entry <-
                    match CareerTables.matchCareerKey (CareerTables.variantKeys substitution) newCareer with
                    | Some k ->
                        match substitution.[k] with
                        | :? JsonObject as e -> e
                        | _ -> JsonObject()
                    | None -> JsonObject()
            let mystic = List.contains "Mystic" character.talents
            let extraOptions = Tables.getStringList "extra_options" entry
            let mysticOptions =
                if mystic then Tables.getStringList "mystic_options" entry else []
            match CareerTables.tryGetArray "table" entry with
            | Some table ->
                // the chapter's d6 table: the roll picks the default sub-career,
                // and every listed career (plus the extra and Mystic-only ones)
                // is offered
                let subRoll = Dice.d6 rng
                let srow = CareerTables.rollInTable table subRoll
                let listed =
                    table
                    |> Seq.choose (fun item ->
                        match item with
                        | :? JsonObject as row -> Some (Tables.getString "variant" row)
                        | _ -> None)
                    |> Seq.toList
                let offered =
                    (listed @ extraOptions @ mysticOptions)
                    |> List.distinct
                    |> List.filter (fun n -> not (isNull (blocks.[n])))
                let subName = Tables.getString "variant" srow
                if List.contains subName offered then
                    let subVariants = JsonObject()
                    for n in offered do
                        subVariants.[n] <- blocks.[n].DeepClone()
                    resolved.["sub_variants"] <- subVariants
                    resolved.["sub_roll"] <- JsonBuild.intNode subRoll
                    resolved.["sub_name"] <- JsonBuild.strNode subName
            | None ->
                let offered =
                    ((CareerTables.tryGetString "career" entry |> Option.toList)
                     @ extraOptions @ mysticOptions)
                    |> List.distinct
                    |> List.filter (fun n -> not (isNull (blocks.[n])))
                if not (List.isEmpty offered) then
                    let subVariants = JsonObject()
                    for n in offered do
                        subVariants.[n] <- blocks.[n].DeepClone()
                    resolved.["sub_variants"] <- subVariants
                    resolved.["sub_name"] <- JsonBuild.strNode offered.Head

    let private imperial (rng: Random) (character: Character) (resolved: JsonObject) : unit =
        let variants = Tables.careerVariantsImperial ()
        match CareerTables.tryGetString "career" resolved with
        | None -> ()
        | Some careerName ->
            match CareerTables.matchCareerKey (CareerTables.variantKeys variants) careerName with
            | None -> ()
            | Some key ->
                match variants.[key] with
                | :? JsonObject as entry ->
                    let subRoll = Dice.d6 rng
                    let srow = CareerTables.rollInTable (CareerTables.getArray "table" entry) subRoll
                    resolved.["sub_variants"] <- (CareerTables.getObject "variants" entry).DeepClone()
                    resolved.["sub_roll"] <- JsonBuild.intNode subRoll
                    resolved.["sub_name"] <- JsonBuild.strNode (Tables.getString "variant" srow)
                    if key = "Military" && character.imperial.clan = Some "Finn" then
                        // Clan Finn may only serve in its own regimental brigade
                        let name = "Military (Clan Regimental Brigade)"
                        resolved.["sub_name"] <- JsonBuild.strNode name
                        let subVariants = JsonObject()
                        match CareerTables.getObject "variants" entry with
                        | v ->
                            match v.[name] with
                            | null -> ()
                            | node -> subVariants.[name] <- node.DeepClone()
                        resolved.["sub_variants"] <- subVariants
                | _ -> ()

    // ------------------------------------------------------------------
    // Resolution
    // ------------------------------------------------------------------

    /// The birth faction shapes its own career table; an organisation the
    /// character joined then replaces individual careers of it (a Brother's
    /// Disciple for Unemployed, a Cartel career for the slot it fills).
    let resolve (rng: Random) (character: Character) (resolved: JsonObject) : unit =
        [ character.faction; character.affiliation ]
        |> List.choose id
        |> List.distinct
        |> List.iter (fun faction ->
            match faction with
            | "Mishima" -> mishima character resolved
            | "Capitol" -> capitol rng resolved
            | "Bauhaus" -> bauhaus rng character resolved
            | "Imperial" -> imperial rng character resolved
            | "Whitestar" -> whitestar rng resolved
            | "Brotherhood" -> brotherhood rng character resolved
            | _ -> ())
        CareerCartel.offer resolved
        CareerLuna.offer resolved
