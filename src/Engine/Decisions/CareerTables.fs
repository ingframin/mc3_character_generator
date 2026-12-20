namespace MC3.Engine.Decisions

open System
open System.Text.Json.Nodes
open MC3.Engine

/// <summary>
/// Career table lookups: rows by column and by name, and the column rolls.
/// (Port of career_tables.py.)
///
/// The career tables replace or extend each other per faction (Capitol adds an
/// Athlete career to column A), so every lookup takes the character's faction.
///
/// A rolled/picked career is described by a result JsonObject built here and
/// in CareerRolling: {"column", "roll", "career", "data", ...}. The "data" row
/// is DeepClone()d out of the cached tables so a result never aliases (and
/// never mutates) the shared table rows. The "roll" may be an int or a list
/// (a row's 'roll' may cover several values), mirroring the Python dict.
/// </summary>
module CareerTables =

    let COLUMNS = [ "A"; "B"; "C"; "D" ]

    // ------------------------------------------------------------------
    // JSON result readers shared by the career modules
    // ------------------------------------------------------------------

    let tryGetString (key: string) (obj: JsonObject) : string option =
        match obj.[key] with
        | :? JsonValue as v ->
            match v.TryGetValue<string>() with
            | true, s -> Some s
            | false, _ -> None
        | _ -> None

    let tryGetInt (key: string) (obj: JsonObject) : int option =
        match obj.[key] with
        | :? JsonValue as v ->
            match v.TryGetValue<int>() with
            | true, i -> Some i
            | false, _ -> None
        | _ -> None

    let tryGetBool (key: string) (obj: JsonObject) : bool option =
        match obj.[key] with
        | :? JsonValue as v ->
            match v.TryGetValue<bool>() with
            | true, b -> Some b
            | false, _ -> None
        | _ -> None

    let tryGetObject (key: string) (obj: JsonObject) : JsonObject option =
        match obj.[key] with
        | :? JsonObject as o -> Some o
        | _ -> None

    let tryGetArray (key: string) (obj: JsonObject) : JsonArray option =
        match obj.[key] with
        | :? JsonArray as a -> Some a
        | _ -> None

    /// A required object property; a missing one is a rule error (Python
    /// would raise KeyError on result["data"]).
    let getObject (key: string) (obj: JsonObject) : JsonObject =
        match tryGetObject key obj with
        | Some o -> o
        | None -> decisionError $"Missing object in result: {key}"

    /// A required array property (Python's entry["table"] KeyError).
    let getArray (key: string) (obj: JsonObject) : JsonArray =
        match tryGetArray key obj with
        | Some a -> a
        | None -> decisionError $"Missing array in table entry: {key}"

    /// Render a JSON value the way a Python f-string would: strings as
    /// themselves, ints plain, bools as True/False, lists as [a, b].
    let rec pyNodeText (node: JsonNode) : string =
        match node with
        | null -> "None"
        | :? JsonValue as v ->
            match v.TryGetValue<string>() with
            | true, s -> s
            | false, _ ->
                match v.TryGetValue<int>() with
                | true, i -> string i
                | false, _ ->
                    match v.TryGetValue<bool>() with
                    | true, b -> if b then "True" else "False"
                    | false, _ -> v.ToString()
        | :? JsonArray as arr ->
            arr
            |> Seq.map (fun item -> pyNodeText item)
            |> String.concat ", "
            |> fun inner -> $"[{inner}]"
        | _ -> node.ToString()

    /// The part of an option id after the first '|' (Python's
    /// option_id.split("|", 1)[-1]); the whole id when there is no '|'.
    let afterFirstPipe (id: string) : string =
        let parts = id.Split([| '|' |], 2)
        parts.[parts.Length - 1]

    /// The first '|'-separated segment of an option id (Python's
    /// option_id.split("|")[0]).
    let firstSegment (id: string) : string =
        id.Split('|').[0]

    /// The last '|'-separated segment of an option id (Python's
    /// option_id.split("|")[-1], splitting on every '|').
    let lastSegment (id: string) : string =
        let parts = id.Split('|')
        parts.[parts.Length - 1]

    /// Python truthiness of a JSON value: null/false/0/""/empty array/empty
    /// object are falsy; everything else is truthy.
    let rec jsonTruthy (node: JsonNode) : bool =
        match node with
        | null -> false
        | :? JsonValue as v ->
            match v.GetValueKind() with
            | System.Text.Json.JsonValueKind.True -> true
            | System.Text.Json.JsonValueKind.False -> false
            | System.Text.Json.JsonValueKind.Null -> false
            | System.Text.Json.JsonValueKind.Number ->
                match v.TryGetValue<int>() with
                | true, i -> i <> 0
                | false, _ ->
                    match v.TryGetValue<double>() with
                    | true, d -> d <> 0.0
                    | false, _ -> true
            | System.Text.Json.JsonValueKind.String ->
                match v.TryGetValue<string>() with
                | true, s -> s <> ""
                | false, _ -> true
            | _ -> true
        | :? JsonArray as arr -> arr.Count > 0
        | :? JsonObject as obj -> obj.Count > 0
        | _ -> false

    /// Python's `if obj.get(key)` truthiness check on a JSON property.
    let flag (key: string) (obj: JsonObject) : bool =
        match obj.[key] with
        | null -> false
        | node -> jsonTruthy node

    /// Copy a table row into a fresh JsonObject with "career" set, the
    /// Python {**block, "career": name} idiom. Values are DeepClone()d.
    let copyWithCareer (block: JsonObject) (career: string) : JsonObject =
        let copy = JsonObject()
        for kvp in block do
            copy.[kvp.Key] <- if isNull kvp.Value then null else kvp.Value.DeepClone()
        copy.["career"] <- JsonBuild.strNode career
        copy

    // ------------------------------------------------------------------
    // career_tables.py
    // ------------------------------------------------------------------

    /// A row that points at another row or column instead of naming a career.
    let isMetaRow (row: JsonObject) : bool =
        let career = (Tables.getString "career" row).ToLowerInvariant()
        career.StartsWith("pick result from") || career.StartsWith("roll on column")

    /// A career table column as the character's faction sees it.
    let careerRows (column: string) (faction: string option) : JsonArray =
        Tables.careerTable faction column

    /// Find a career's table row by (fuzzy) name across all columns.
    /// Returns the column and the row. Falls back to the Heretic professions.
    let careerRow (careerName: string) (faction: string option) : string * JsonObject =
        let found =
            COLUMNS
            |> List.tryPick (fun column ->
                careerRows column faction
                |> Seq.tryPick (fun item ->
                    match item with
                    | :? JsonObject as row ->
                        // Python: career_name in row["career"] (substring, case-sensitive)
                        if (Tables.getString "career" row).Contains(careerName) then Some (column, row)
                        else None
                    | _ -> None))
        match found with
        | Some (column, row) -> column, row
        | None ->
            match Tables.hereticCareers().[careerName] with
            | :? JsonObject as row -> "-", row
            | _ -> decisionError $"Unknown career: {careerName}"

    /// Career table skill lists, without free-text placeholders like
    /// 'Any other' / 'Any skill' (the player picks those separately).
    let rowSkills (row: JsonObject) (key: string) : string list =
        let raw =
            match row.[key] with
            | null -> []
            | :? JsonValue as v ->
                match v.TryGetValue<string>() with
                | true, s -> [ s ]
                | false, _ -> []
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
        raw |> List.filter (fun s -> Set.contains s Tables.skillNames)

    /// Expand an education's free-career grant into concrete career names.
    ///
    /// The F# Character records free careers as a flat string list (Model.fs),
    /// so one grant is one string here; a list-valued grant in the education
    /// tables is flattened into separate entries when it is recorded (Decision
    /// 5). The "Any from primary career table" directive expands to every
    /// non-meta career of columns A and B.
    let freeCareerNames (entry: string) : string list =
        let name = entry.Trim()
        if name.ToLowerInvariant().StartsWith("any from primary career table") then
            [ "A"; "B" ]
            |> List.collect (fun column ->
                Tables.primaryCareers column
                |> Seq.choose (fun item ->
                    match item with
                    | :? JsonObject as row when not (isMetaRow row) ->
                        Some (Tables.getString "career" row)
                    | _ -> None)
                |> Seq.toList)
            |> List.distinct
        else
            [ name ]

    /// The row a roll lands on; a row's 'roll' may be a list of values.
    let rowForRoll (rows: JsonArray) (roll: int) (what: string) : JsonObject =
        Tables.lookup rows roll what

    /// The table row for a roll; a row's 'roll' may be a list of values.
    let rollInTable (table: JsonArray) (roll: int) : JsonObject =
        rowForRoll table roll "table row"

    /// Case-insensitive match of a career name against variant keys,
    /// allowing prefix matches. Keys are tried in order.
    let matchCareerKey (keys: seq<string>) (career: string) : string option =
        let lowered = career.ToLowerInvariant()
        keys
        |> Seq.tryFind (fun key ->
            lowered = key.ToLowerInvariant() || lowered.StartsWith(key.ToLowerInvariant()))

    /// The keys of a variants JsonObject, in order.
    let variantKeys (variants: JsonObject) : string list =
        variants |> Seq.map (fun kvp -> kvp.Key) |> Seq.toList

    /// Roll 1d6 on a career column, following its meta rows.
    let rec rollColumn (rng: Random) (column: string) (faction: string option) : JsonObject =
        let roll = Dice.d6 rng
        let row = rowForRoll (careerRows column faction) roll $"career on Column {column}"
        if not (isMetaRow row) then
            let result = JsonObject()
            result.["column"] <- JsonBuild.strNode column
            result.["roll"] <- JsonBuild.intNode roll
            result.["career"] <- JsonBuild.strNode (Tables.getString "career" row)
            result.["data"] <- row.DeepClone()
            result
        else
            // "Pick result from Column A" -> "A"; "Roll on Column B" -> "B"
            let target =
                let parts = (Tables.getString "career" row).Split(' ')
                parts.[parts.Length - 1].ToUpperInvariant()
            if List.contains target COLUMNS && target <> column then
                rollColumn rng target faction
            else
                rollColumnRestricted rng column faction

    /// A meta row's own roll: pick another, non-meta row of the same column.
    and rollColumnRestricted (rng: Random) (column: string) (faction: string option) : JsonObject =
        let rows =
            careerRows column faction
            |> Seq.choose (fun item ->
                match item with
                | :? JsonObject as row when not (isMetaRow row) -> Some row
                | _ -> None)
            |> Seq.toList
        let row = Dice.pick rng rows
        let result = JsonObject()
        result.["column"] <- JsonBuild.strNode column
        result.["roll"] <-
            row.["roll"] |> Option.ofObj |> Option.map (fun n -> n.DeepClone()) |> Option.toObj
        result.["career"] <- JsonBuild.strNode (Tables.getString "career" row)
        result.["data"] <- row.DeepClone()
        result
