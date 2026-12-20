namespace MC3.Engine

open System
open System.Collections.Concurrent
open System.IO
open System.Text.Json
open System.Text.Json.Nodes

/// <summary>
/// Single gateway to the lifepath data files in ./tables/*.json.
/// The tables are static JSON resources, loaded once and cached.
/// This module is the only place that knows about file names and file layout:
/// the rules engine asks for tables in domain terms and never touches the
/// filesystem. JSON rows are represented as JsonObject/JsonArray for
/// flexibility, mirroring the Python dict-based access patterns.
/// </summary>
module Tables =

    /// Directory holding the data folders (tables/, templates/).
    /// In a published app the data folders are next to the executable;
    /// otherwise they live in the output directory (copied by the .fsproj).
    let appDir () : string =
        AppContext.BaseDirectory

    let tableDir : string =
        Path.Combine(appDir (), "tables")

    // Cache for loaded JSON files
    let private cache = ConcurrentDictionary<string, JsonNode>()

    /// Load and cache a JSON file from the tables directory.
    let load (name: string) : JsonNode =
        cache.GetOrAdd(name, fun n ->
            let path = Path.Combine(tableDir, n)
            if not (File.Exists path) then
                decisionError $"Table file not found: {n}"
            let json = File.ReadAllText(path)
            JsonNode.Parse(json)
            |> Option.ofObj
            |> Option.defaultWith (fun () -> decisionError $"Failed to parse JSON: {n}")
        )

    /// Load a faction-variant table file (&lt;base&gt;_&lt;faction&gt;.json), if it exists.
    let loadVariant (baseName: string) (faction: string option) : JsonNode option =
        match faction with
        | None -> None
        | Some f ->
            let fname = $"{baseName}_{f.ToLowerInvariant()}.json"
            let path = Path.Combine(tableDir, fname)
            if File.Exists path then Some (load fname) else None

    // ------------------------------------------------------------------
    // Row lookups shared by the table-specific accessors below
    // ------------------------------------------------------------------

    /// Whether a table row covers a roll; a row's 'roll' may be a list.
    let coversRoll (row: JsonObject) (roll: int) : bool =
        match row.["roll"] with
        | null -> false
        | :? JsonValue as v ->
            match v.TryGetValue<int>() with
            | true, value -> value = roll
            | false, _ -> false
        | :? JsonArray as arr ->
            arr |> Seq.exists (fun item ->
                match item with
                | :? JsonValue as v ->
                    match v.TryGetValue<int>() with
                    | true, value -> value = roll
                    | false, _ -> false
                | _ -> false)
        | _ -> false

    /// The first row covering a roll, or None when the table has no such row.
    let findRow (rows: JsonArray) (roll: int) : JsonObject option =
        rows
        |> Seq.tryPick (fun item ->
            match item with
            | :? JsonObject as row when coversRoll row roll -> Some row
            | _ -> None)

    /// The row whose 'roll' is (or contains) the given roll. Raises on miss.
    let lookup (rows: JsonArray) (roll: int) (what: string) : JsonObject =
        match findRow rows roll with
        | Some row -> row
        | None -> decisionError $"No {what} for roll {roll}"

    /// The row whose [min, max] band contains the given value.
    let boundedLookup (rows: JsonArray) (value: int) (what: string) : JsonObject =
        rows
        |> Seq.tryPick (fun item ->
            match item with
            | :? JsonObject as row ->
                let lo = row.["min"] |> Option.ofObj |> Option.bind (fun n ->
                    match n with
                    | :? JsonValue as v ->
                        match v.TryGetValue<int>() with
                        | true, x -> Some x
                        | _ -> None
                    | _ -> None)
                let hi = row.["max"] |> Option.ofObj |> Option.bind (fun n ->
                    match n with
                    | :? JsonValue as v ->
                        match v.TryGetValue<int>() with
                        | true, x -> Some x
                        | _ -> None
                    | _ -> None)
                let loOk = match lo with None -> true | Some l -> value >= l
                let hiOk = match hi with None -> true | Some h -> value <= h
                if loOk && hiOk then Some row else None
            | _ -> None)
        |> Option.defaultWith (fun () -> decisionError $"No {what} for {value}")

    // Helper to get a JsonArray from a JsonNode
    let private asArray (node: JsonNode) : JsonArray =
        match node with
        | :? JsonArray as arr -> arr
        | _ -> decisionError "Expected a JSON array"

    // Helper to get a JsonObject from a JsonNode
    let private asObject (node: JsonNode) : JsonObject =
        match node with
        | :? JsonObject as obj -> obj
        | _ -> decisionError "Expected a JSON object"

    // Helper: get a string value from a JsonObject property
    let getString (key: string) (row: JsonObject) : string =
        match row.[key] with
        | null -> ""
        | :? JsonValue as v ->
            match v.TryGetValue<string>() with
            | true, s -> s
            | false, _ -> ""
        | _ -> ""

    // Helper: get an int value from a JsonObject property
    let getInt (key: string) (row: JsonObject) : int =
        match row.[key] with
        | null -> 0
        | :? JsonValue as v ->
            match v.TryGetValue<int>() with
            | true, i -> i
            | false, _ -> 0
        | _ -> 0

    // Helper: get a string list from a JsonObject property
    let getStringList (key: string) (row: JsonObject) : string list =
        match row.[key] with
        | null -> []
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

    // ------------------------------------------------------------------
    // Character basics
    // ------------------------------------------------------------------

    let attributes () : JsonArray = load "attributes.json" |> asArray
    let skills () : JsonArray = load "skills.json" |> asArray
    let talents () : JsonArray = load "talents.json" |> asArray
    let aspects () : JsonObject = load "aspects.json" |> asObject
    let damageBonus () : JsonArray = load "damage_bonus.json" |> asArray
    let startingWounds () : JsonArray = load "starting_wounds.json" |> asArray
    let relationships () : JsonArray = load "relationships.json" |> asArray

    /// Every skill name, built once and cached.
    let private skillNamesLazy = lazy (
        skills ()
        |> Seq.choose (fun item ->
            match item with
            | :? JsonObject as row ->
                match row.["skill"] with
                | :? JsonValue as v ->
                    match v.TryGetValue<string>() with
                    | true, s -> Some s
                    | _ -> None
                | _ -> None
            | _ -> None)
        |> Set.ofSeq
    )
    let skillNames : Set<string> = skillNamesLazy.Value

    let aspectNames () : string list =
        match aspects().["aspects"] with
        | :? JsonArray as arr ->
            arr
            |> Seq.choose (fun item ->
                match item with
                | :? JsonObject as obj -> Some (getString "name" obj)
                | _ -> None)
            |> Seq.toList
        | _ -> []

    let aspectByName (name: string option) : JsonObject option =
        match name with
        | None -> None
        | Some n ->
            match aspects().["aspects"] with
            | :? JsonArray as arr ->
                arr
                |> Seq.tryPick (fun item ->
                    match item with
                    | :? JsonObject as obj when getString "name" obj = n -> Some obj
                    | _ -> None)
            | _ -> None

    let damageBonusFor (value: int) : int =
        getInt "bonus" (boundedLookup (damageBonus ()) value "damage bonus")

    let woundsFor (physiquePlusStrength: int) : JsonObject =
        boundedLookup (startingWounds ()) physiquePlusStrength "wounds row"

    // ------------------------------------------------------------------
    // Decision 2: factions and heritage
    // ------------------------------------------------------------------

    let factions () : JsonArray = load "factions_heritage.json" |> asArray
    let factionEvents () : JsonArray = load "faction_events.json" |> asArray

    let factionByName (name: string) : JsonObject =
        factions ()
        |> Seq.tryPick (fun item ->
            match item with
            | :? JsonObject as row when getString "name" row = name -> Some row
            | _ -> None)
        |> Option.defaultWith (fun () -> decisionError $"Unknown faction: {name}")

    /// The Heritage Table: the six major corporations (id > 3).
    let heritageFactions () : JsonObject list =
        factions ()
        |> Seq.choose (fun item ->
            match item with
            | :? JsonObject as row when getInt "id" row > 3 -> Some row
            | _ -> None)
        |> Seq.toList

    let factionEventFor (factionName: string) (roll: int) : string =
        let row = lookup (factionEvents ()) roll "faction event"
        getString factionName row

    // ------------------------------------------------------------------
    // Decision 3: social status (core table and faction variants)
    // ------------------------------------------------------------------

    let socialStatus () : JsonArray = load "social_status.json" |> asArray
    let socialStatusEquipment () : JsonArray = load "social_status_equipment.json" |> asArray

    /// The social status table for a faction (the core table if it has none).
    let statusTable (faction: string option) : JsonArray =
        match loadVariant "social_status" faction with
        | Some node -> asArray node
        | None -> socialStatus ()

    /// The equipment/items-of-interest table for a faction's statuses.
    let statusEquipmentTable (faction: string option) : JsonArray =
        match loadVariant "social_status_equipment" faction with
        | Some node -> asArray node
        | None -> socialStatusEquipment ()

    // ------------------------------------------------------------------
    // Decision 4: environment
    // ------------------------------------------------------------------

    let environment () : JsonArray = load "environment_table.json" |> asArray
    let region () : JsonArray = load "region_table.json" |> asArray
    let regionalEquipment () : JsonArray = load "regional_equipment.json" |> asArray
    let environmentWhitestar () : JsonArray = load "environment_whitestar.json" |> asArray
    let heritageWhitestar () : JsonArray = load "heritage_whitestar.json" |> asArray
    let regionsWhitestar () : JsonArray = load "regions_whitestar.json" |> asArray

    let environmentFor (roll: int) : JsonObject =
        lookup (environment ()) roll "table row"

    // ------------------------------------------------------------------
    // Decision 5: education (core table and faction variants)
    // ------------------------------------------------------------------

    let educationNames () : JsonArray = load "education.json" |> asArray

    let education (column: string) : JsonArray =
        load $"education{column}.json" |> asArray

    let educationFor (column: string) (roll: int) : JsonObject =
        lookup (education column) roll "table row"

    /// Find a core education stat block by exact description text.
    let educationByName (name: string) : JsonObject option =
        let aliases = Map.ofList [
            "Officer Trained", "Officer Training"
            "Post Graduate Technical", "Post Graduate Technical/Scientific"
            "Post Graduate Scientific", "Post Graduate Technical/Scientific"
            "Managerial Experience", "Management Experience"
        ]
        let resolved = Map.tryFind name aliases |> Option.defaultValue name
        [ "A"; "B"; "C" ]
        |> Seq.collect (fun col -> education col |> Seq.cast<JsonObject>)
        |> Seq.tryFind (fun row -> getString "description" row = resolved)

    let educationNamesCapitol () : JsonObject = load "education_capitol_names.json" |> asObject
    let educationCapitolBlocks () : JsonArray = load "education_capitol.json" |> asArray
    let educationMishimaBlocks () : JsonArray = load "education_mishima.json" |> asArray

    let educationMishimaTable (caste: string) : JsonArray =
        match load "education_mishima_tables.json" with
        | :? JsonObject as obj ->
            match obj.[caste] with
            | :? JsonArray as arr -> arr
            | _ -> JsonArray()
        | _ -> JsonArray()

    let educationCybertronicTable (pillar: string) : JsonArray =
        match load "education_cybertronic.json" with
        | :? JsonObject as obj ->
            match obj.[pillar] with
            | :? JsonArray as arr -> arr
            | _ -> JsonArray()
        | _ -> JsonArray()

    // ------------------------------------------------------------------
    // Event tables (factions with their own tables replace the core ones)
    // ------------------------------------------------------------------

    let adolescentEvents () : JsonArray = load "adolescent_events.json" |> asArray
    let careerEvents () : JsonArray = load "career_events.json" |> asArray

    let adolescentEventTable (faction: string option) : JsonArray =
        match loadVariant "adolescent_events" faction with
        | Some node -> asArray node
        | None -> adolescentEvents ()

    let careerEventTable (faction: string option) : JsonArray =
        match loadVariant "career_events" faction with
        | Some node -> asArray node
        | None -> careerEvents ()

    let adolescentEventFor (faction: string option) (roll: int) : JsonObject =
        lookup (adolescentEventTable faction) roll "table row"

    let careerEventFor (roll: int) (faction: string option) : JsonObject =
        lookup (careerEventTable faction) roll "career event"

    let adolescentEventTiffTable () : JsonArray =
        load "adolescent_events_cybertronic_tiff.json" |> asArray

    let adolescentEventTiff (roll: int) : JsonObject =
        lookup (adolescentEventTiffTable ()) roll "TIFF adolescent event"

    // ------------------------------------------------------------------
    // Decision 6: primary careers
    // ------------------------------------------------------------------

    let primaryCareers (column: string) : JsonArray =
        load $"primary_career_table{column}.json" |> asArray

    /// A career column as the character's faction sees it.
    let careerTable (faction: string option) (column: string) : JsonArray =
        match faction with
        | Some f ->
            let name = $"primary_career_table{column}_{f.ToLowerInvariant()}.json"
            let path = Path.Combine(tableDir, name)
            if File.Exists path then load name |> asArray
            else primaryCareers column
        | None -> primaryCareers column

    let careerVariantsMishima () : JsonObject = load "primary_career_variants_mishima.json" |> asObject
    let careerVariantsCapitol () : JsonObject = load "primary_career_variants_capitol.json" |> asObject
    let careerVariantsBauhaus () : JsonObject = load "primary_career_variants_bauhaus.json" |> asObject
    let careerVariantsCybertronic () : JsonObject = load "primary_career_variants_cybertronic.json" |> asObject
    let careerVariantsImperial () : JsonObject = load "primary_career_variants_imperial.json" |> asObject
    let careerVariantsWhitestar () : JsonObject = load "primary_career_variants_whitestar.json" |> asObject
    let careerVariantsBrotherhood () : JsonObject = load "primary_career_variants_brotherhood.json" |> asObject
    let careerVariantsCartel () : JsonObject = load "primary_career_variants_cartel.json" |> asObject
    let careerVariantsLuna () : JsonObject = load "primary_career_variants_luna.json" |> asObject
    let cartelSettlement () : JsonObject = load "cartel_settlement.json" |> asObject
    let unemploymentBauhaus () : JsonObject = load "unemployment_bauhaus.json" |> asObject

    let imperialClans () : JsonArray = load "imperial_clans.json" |> asArray
    let imperialEducationBlocks () : JsonArray = load "education_imperial.json" |> asArray

    /// One clan's entry; a clan that shares another's tables (Smythe) is
    /// filled in from the clan it copies.
    let imperialClan (name: string option) : JsonObject option =
        match name with
        | None -> None
        | Some n ->
            let clans = imperialClans ()
            let entry =
                clans
                |> Seq.tryPick (fun item ->
                    match item with
                    | :? JsonObject as row when getString "clan" row = n -> Some row
                    | _ -> None)
            match entry with
            | None -> None
            | Some e ->
                let alias = e.["alias_of"] |> Option.ofObj
                match alias with
                | None -> Some e
                | Some (:? JsonValue as v) ->
                    match v.TryGetValue<string>() with
                    | true, aliasName ->
                        let baseClan =
                            clans
                            |> Seq.tryPick (fun item ->
                                match item with
                                | :? JsonObject as row when getString "clan" row = aliasName -> Some row
                                | _ -> None)
                        match baseClan with
                        | None -> Some e
                        | Some b ->
                            // Merge: base properties first, then own (minus roll/alias_of)
                            let merged = JsonObject()
                            for kvp in b do
                                if kvp.Key <> "roll" then
                                    merged.[kvp.Key] <- kvp.Value |> Option.ofObj |> Option.map (fun n -> n.DeepClone()) |> Option.toObj
                            for kvp in e do
                                if kvp.Key <> "roll" && kvp.Key <> "alias_of" then
                                    merged.[kvp.Key] <- kvp.Value |> Option.ofObj |> Option.map (fun n -> n.DeepClone()) |> Option.toObj
                            Some merged
                    | false, _ -> Some e
                | Some _ -> Some e

    let imperialEducationField (name: string option) : string option =
        match name with
        | None -> None
        | Some n ->
            imperialEducationBlocks ()
            |> Seq.tryPick (fun item ->
                match item with
                | :? JsonObject as row when getString "description" row = n ->
                    match row.["speciality"] with
                    | :? JsonValue as v ->
                        match v.TryGetValue<string>() with
                        | true, s -> Some s
                        | _ -> None
                    | _ -> None
                | _ -> None)

    // ------------------------------------------------------------------
    // Decision 7: iconic careers
    // ------------------------------------------------------------------

    /// Every iconic career file name, sorted (core book first).
    let private iconicFilesLazy = lazy (
        if Directory.Exists tableDir then
            Directory.GetFiles(tableDir, "iconic_careers*.json")
            |> Array.map Path.GetFileName
            |> Array.sort
            |> Array.toList
        else []
    )
    let private iconicFiles : string list = iconicFilesLazy.Value

    /// Every iconic career, core book first then the faction source books.
    let iconicCareers () : JsonObject list =
        iconicFiles
        |> List.collect (fun name ->
            load name
            |> asArray
            |> Seq.choose (fun item -> match item with :? JsonObject as o -> Some o | _ -> None)
            |> Seq.toList)

    // ------------------------------------------------------------------
    // Decision 3 (Bauhaus variant): noble houses
    // ------------------------------------------------------------------

    let nobleHousesBauhaus () : JsonObject = load "noble_houses_bauhaus.json" |> asObject

    // ------------------------------------------------------------------
    // The Dark Soul book: Heretic cults, Ranks, events and professions
    // ------------------------------------------------------------------

    let hereticCults () : JsonArray = load "heretic_cults.json" |> asArray
    let hereticRanks () : JsonArray = load "heretic_ranks.json" |> asArray
    let hereticEvents () : JsonObject = load "heretic_events.json" |> asObject
    let hereticCareers () : JsonObject = load "heretic_careers.json" |> asObject
    let iconicCareersHeretic () : JsonArray = load "iconic_careers_heretic.json" |> asArray

    /// The general Dark Symmetry Gifts available to all Heretics.
    let darkGifts () : string list =
        load "dark_gifts.json"
        |> asArray
        |> Seq.choose (fun item ->
            match item with
            | :? JsonObject as row -> Some (getString "name" row)
            | _ -> None)
        |> Seq.toList

    /// The Dark Gifts of one Patron Apostle's Pattern.
    let darkGiftPattern (apostle: string option) : string list =
        match apostle with
        | None -> []
        | Some a ->
            match load "dark_gift_patterns.json" with
            | :? JsonObject as obj ->
                match obj.[a] with
                | :? JsonArray as arr ->
                    arr
                    |> Seq.choose (fun item ->
                        match item with
                        | :? JsonValue as v ->
                            match v.TryGetValue<string>() with
                            | true, s -> Some s
                            | _ -> None
                        | _ -> None)
                    |> Seq.toList
                | _ -> []
            | _ -> []
