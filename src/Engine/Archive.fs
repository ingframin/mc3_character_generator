namespace MC3.Engine

open System
open System.IO
open System.Text.Json.Nodes
open Microsoft.Data.Sqlite

/// <summary>
/// SQLite archive of generated characters. Port of archive.py.
///
/// Generated characters are stored in a local SQLite database so they survive
/// the session: the database lives in the dedicated archive/ folder next to
/// the application data as archive.db. The folder and database are created on
/// first use; nothing is written until the first character is archived.
///
/// One archived character is one row in characters plus its skills and talents
/// in the child tables. The full lifepath export (Lifepath.toDict) is kept in
/// characters.json so an archived character can be rebuilt exactly
/// (Lifepath.fromDict). The columns mirror the most searchable fields of that
/// JSON so searching and listing never have to parse JSON; update() keeps both
/// in sync when a field is edited.
///
/// This module is engine-side: it imports no UI toolkit, only Tables (for the
/// app folder) and the shared rule-error type.
/// </summary>
module Archive =

    /// Dedicated folder holding the archive database.
    let private archiveDir = Path.Combine(Tables.appDir(), "archive")

    /// The SQLite database file inside the archive folder.
    let dbPath = Path.Combine(archiveDir, "archive.db")

    /// Schema version, stored in PRAGMA user_version.
    let private schemaVersion = 1

    /// The archive schema (single source of truth). IF NOT EXISTS keeps
    /// re-opening an existing database a no-op.
    let private schema =
        """
CREATE TABLE IF NOT EXISTS characters (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    name            TEXT    NOT NULL DEFAULT '',
    faction         TEXT,
    affiliation     TEXT,
    heritage        TEXT,
    social_status   TEXT,
    education       TEXT,
    environment     TEXT,
    age             INTEGER NOT NULL DEFAULT 16,
    life_points     INTEGER NOT NULL DEFAULT 0,
    chronicle_points INTEGER NOT NULL DEFAULT 0,
    earnings_rating INTEGER NOT NULL DEFAULT 0,
    iconic_career   TEXT,
    careers         TEXT    NOT NULL DEFAULT '[]',
    tags            TEXT    NOT NULL DEFAULT '',
    notes           TEXT    NOT NULL DEFAULT '',
    done            INTEGER NOT NULL DEFAULT 0,
    json            TEXT    NOT NULL,
    created_at      TEXT    NOT NULL,
    updated_at      TEXT    NOT NULL
);
CREATE TABLE IF NOT EXISTS character_skills (
    character_id    INTEGER NOT NULL REFERENCES characters(id) ON DELETE CASCADE,
    skill           TEXT    NOT NULL,
    expertise       INTEGER NOT NULL DEFAULT 0,
    focus           INTEGER NOT NULL DEFAULT 0,
    signature       INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (character_id, skill)
);
CREATE TABLE IF NOT EXISTS character_talents (
    character_id    INTEGER NOT NULL REFERENCES characters(id) ON DELETE CASCADE,
    talent          TEXT    NOT NULL,
    PRIMARY KEY (character_id, talent)
);
CREATE INDEX IF NOT EXISTS idx_characters_name    ON characters(name);
CREATE INDEX IF NOT EXISTS idx_characters_faction ON characters(faction);
CREATE INDEX IF NOT EXISTS idx_skills_skill       ON character_skills(skill);
CREATE INDEX IF NOT EXISTS idx_talents_talent     ON character_talents(talent);
"""

    /// Text columns of characters the edit form may change.
    let private editableText =
        [ "name"; "faction"; "affiliation"; "heritage"; "social_status"
          "education"; "environment"; "iconic_career"; "tags"; "notes" ]

    /// Integer columns of characters the edit form may change.
    let private editableInt =
        [ "age"; "life_points"; "chronicle_points"; "earnings_rating" ]

    /// Every column the edit form may change.
    let private editableFields = editableText @ editableInt

    /// The editable columns that also exist in the character dict of the stored
    /// JSON export; update() writes them back into the JSON. "tags" and "notes"
    /// are archive-only metadata and are deliberately not mirrored.
    let private mirroredInJson =
        [ "name"; "faction"; "affiliation"; "heritage"; "social_status"
          "education"; "environment"; "age"; "life_points"; "chronicle_points"
          "earnings_rating"; "iconic_career" ]

    /// ISO 8601 UTC timestamp with second resolution (as the Python original).
    let private now () : string =
        DateTime.UtcNow.ToString("yyyy-MM-dd'T'HH:mm:ss'+00:00'")

    // ------------------------------------------------------------------
    // Connection and low-level helpers
    // ------------------------------------------------------------------

    /// Open the archive database, creating folder, file and schema if needed.
    /// A fresh connection per call keeps the store safe under a threaded
    /// server; foreign keys are enforced per connection.
    let private connect () : SqliteConnection =
        Directory.CreateDirectory(archiveDir) |> ignore
        let con = new SqliteConnection($"Data Source={dbPath}")
        con.Open()
        use fkCmd = con.CreateCommand()
        fkCmd.CommandText <- "PRAGMA foreign_keys = ON;"
        fkCmd.ExecuteNonQuery() |> ignore
        use schemaCmd = con.CreateCommand()
        schemaCmd.CommandText <- schema
        schemaCmd.ExecuteNonQuery() |> ignore
        use verCmd = con.CreateCommand()
        verCmd.CommandText <- "PRAGMA user_version;"
        let current = verCmd.ExecuteScalar() :?> int64
        if current < int64 schemaVersion then
            use setCmd = con.CreateCommand()
            let stmt = "PRAGMA user_version = " + string schemaVersion + ";"
            setCmd.CommandText <- stmt
            setCmd.ExecuteNonQuery() |> ignore
        con

    /// Create the archive folder, database and schema if they do not exist.
    let init () : unit =
        use con = connect ()
        ()

    /// Convert a SQLite value to a JsonNode. SQLite INTEGER arrives as int64
    /// and is narrowed to int32 when it fits, because the table accessors read
    /// numbers with TryGetValue&lt;int&gt; (which does not convert int64).
    /// TEXT->string, REAL->double; null stays null.
    let private jsonNodeOfValue (value: obj) : JsonNode =
        match value with
        | null -> null
        | :? int64 as i ->
            if i >= int64 Int32.MinValue && i <= int64 Int32.MaxValue then
                JsonValue.Create(int i) :> JsonNode
            else
                JsonValue.Create(i) :> JsonNode
        | :? int32 as i -> JsonValue.Create(i) :> JsonNode
        | :? string as s -> JsonValue.Create(s) :> JsonNode
        | :? double as d -> JsonValue.Create(d) :> JsonNode
        | :? bool as b -> JsonValue.Create(b) :> JsonNode
        | other -> JsonValue.Create(other.ToString()) :> JsonNode

    /// The current row of a data reader as a JsonObject keyed by column name.
    let private readerRowToJson (reader: SqliteDataReader) : JsonObject =
        let obj = JsonObject()
        for i in 0 .. reader.FieldCount - 1 do
            let name = reader.GetName(i)
            if reader.IsDBNull(i) then
                obj.[name] <- null
            else
                obj.[name] <- jsonNodeOfValue (reader.GetValue(i))
        obj

    /// Bind a parameter, mapping null to DBNull.
    let private addParam (cmd: SqliteCommand) (name: string) (value: obj) : unit =
        cmd.Parameters.AddWithValue(name, if isNull value then box DBNull.Value else value)
        |> ignore

    /// Bind an optional string parameter (None -> DBNull).
    let private addOptParam (cmd: SqliteCommand) (name: string) (value: string option) : unit =
        match value with
        | Some v -> addParam cmd name (box v)
        | None -> addParam cmd name null

    /// Run a query and return every row as a JsonObject list. The rows are
    /// parentless (held in an F# list, not a JsonArray) so callers can place
    /// them into a JsonArray without violating the JsonNode single-parent rule.
    let private queryAll (con: SqliteConnection) (sql: string)
            (parameters: (string * obj) list) : JsonObject list =
        use cmd = con.CreateCommand()
        cmd.CommandText <- sql
        parameters |> List.iter (fun (n, v) -> addParam cmd n v)
        use reader = cmd.ExecuteReader()
        let rows = ResizeArray<JsonObject>()
        while reader.Read() do
            rows.Add(readerRowToJson reader)
        rows |> Seq.toList

    /// Place parentless rows into a fresh JsonArray.
    let private jsonArrayOf (rows: JsonObject list) : JsonArray =
        let arr = JsonArray()
        rows |> List.iter (fun r -> arr.Add(r))
        arr

    /// Run a query and return the first row as a JsonObject, if any.
    let private queryOne (con: SqliteConnection) (sql: string)
            (parameters: (string * obj) list) : JsonObject option =
        use cmd = con.CreateCommand()
        cmd.CommandText <- sql
        parameters |> List.iter (fun (n, v) -> addParam cmd n v)
        use reader = cmd.ExecuteReader()
        if reader.Read() then Some (readerRowToJson reader) else None

    /// Run a non-query command inside a transaction; returns rows affected.
    let private execute (con: SqliteConnection) (tx: SqliteTransaction)
            (sql: string) (parameters: (string * obj) list) : int =
        use cmd = con.CreateCommand()
        cmd.Transaction <- tx
        cmd.CommandText <- sql
        parameters |> List.iter (fun (n, v) -> addParam cmd n v)
        cmd.ExecuteNonQuery()

    /// Escape a search term for LIKE ... ESCAPE '\'.
    let private likeEscape (value: string) : string =
        value.Replace("\\", "\\\\").Replace("%", "\\%").Replace("_", "\\_")

    /// Parse a JSON text column into a JsonNode (null when empty/unparseable).
    let private parseJsonText (text: string) : JsonNode =
        if String.IsNullOrEmpty text then null
        else
            try JsonNode.Parse(text)
            with _ -> null

    /// Attach the parsed careers array as "careers_list" to a row.
    let private addCareersList (row: JsonObject) : JsonObject =
        let careersText = Tables.getString "careers" row
        let parsed = parseJsonText careersText
        row.["careers_list"] <-
            match parsed with
            | null -> JsonArray() :> JsonNode
            | p -> p
        row

    // ------------------------------------------------------------------
    // Storing
    // ------------------------------------------------------------------

    /// Archive the lifepath's character; returns the new row id.
    let save (state: LifepathState) (name: string option) (tags: string)
            (notes: string) : int =
        let character = state.character
        let resolvedName =
            let candidate =
                match name with
                | Some n when not (String.IsNullOrWhiteSpace n) -> n
                | _ ->
                    if String.IsNullOrWhiteSpace character.name then "Unnamed"
                    else character.name
            let trimmed = candidate.Trim()
            if String.IsNullOrEmpty trimmed then "Unnamed" else trimmed
        let nowStr = now ()
        let payload = (Lifepath.toDict state).ToJsonString()
        let careersJson = (JsonBuild.strListNode character.careers).ToJsonString()
        use con = connect ()
        use tx = con.BeginTransaction()
        let insertSql =
            "INSERT INTO characters (name, faction, affiliation, heritage, social_status, education, environment, age, life_points, chronicle_points, earnings_rating, iconic_career, careers, tags, notes, done, json, created_at, updated_at) VALUES ($name,$faction,$affiliation,$heritage,$social_status,$education,$environment,$age,$life_points,$chronicle_points,$earnings_rating,$iconic_career,$careers,$tags,$notes,$done,$json,$created_at,$updated_at);"
        use cmd = con.CreateCommand()
        cmd.Transaction <- tx
        cmd.CommandText <- insertSql
        addParam cmd "$name" (box resolvedName)
        addOptParam cmd "$faction" character.faction
        addOptParam cmd "$affiliation" character.affiliation
        addOptParam cmd "$heritage" character.heritage
        addOptParam cmd "$social_status" character.socialStatus
        addOptParam cmd "$education" character.education
        addOptParam cmd "$environment" character.environment
        addParam cmd "$age" (box character.age)
        addParam cmd "$life_points" (box character.lifePoints)
        addParam cmd "$chronicle_points" (box character.chroniclePoints)
        addParam cmd "$earnings_rating" (box character.earningsRating)
        addOptParam cmd "$iconic_career" character.iconicCareer
        addParam cmd "$careers" (box careersJson)
        addParam cmd "$tags" (box (tags.Trim()))
        addParam cmd "$notes" (box (notes.Trim()))
        addParam cmd "$done" (box (if state.isDone then 1 else 0))
        addParam cmd "$json" (box payload)
        addParam cmd "$created_at" (box nowStr)
        addParam cmd "$updated_at" (box nowStr)
        cmd.ExecuteNonQuery() |> ignore
        use idCmd = con.CreateCommand()
        idCmd.Transaction <- tx
        idCmd.CommandText <- "SELECT last_insert_rowid();"
        let cid = idCmd.ExecuteScalar() :?> int64 |> int
        // skills (only trained or signature), sorted by name
        character.skills
        |> Map.toList
        |> List.sortBy fst
        |> List.filter (fun (_, s) -> s.expertise <> 0 || s.focus <> 0 || s.signature)
        |> List.iter (fun (skillName, s) ->
            execute con tx
                "INSERT OR REPLACE INTO character_skills (character_id, skill, expertise, focus, signature) VALUES ($cid,$skill,$expertise,$focus,$signature);"
                [ "$cid", box cid
                  "$skill", box skillName
                  "$expertise", box s.expertise
                  "$focus", box s.focus
                  "$signature", box (if s.signature then 1 else 0) ]
            |> ignore)
        // talents, sorted and de-duplicated
        character.talents
        |> List.distinct
        |> List.sort
        |> List.iter (fun talent ->
            execute con tx
                "INSERT OR REPLACE INTO character_talents (character_id, talent) VALUES ($cid,$talent);"
                [ "$cid", box cid; "$talent", box talent ]
            |> ignore)
        tx.Commit()
        cid

    // ------------------------------------------------------------------
    // Reading and searching
    // ------------------------------------------------------------------

    /// The shared row query behind list and search: newest first, optionally
    /// filtered by a search term and/or an exact faction.
    let private queryCharacters (search: string) (faction: string) : JsonArray =
        let clauses = ResizeArray<string>()
        let parameters = ResizeArray<string * obj>()
        let nextParam () =
            let pname = "$p" + string parameters.Count
            pname
        if not (String.IsNullOrEmpty search) then
            let term = box ("%" + likeEscape search + "%")
            let cols =
                [ "name"; "faction"; "affiliation"; "heritage"; "social_status"
                  "education"; "environment"; "iconic_career"; "careers"
                  "tags"; "notes" ]
            let likes = ResizeArray<string>()
            for col in cols do
                let pname = nextParam ()
                likes.Add("c." + col + " LIKE " + pname + " ESCAPE '\\'")
                parameters.Add(pname, term)
            let pskill = nextParam ()
            likes.Add("EXISTS (SELECT 1 FROM character_skills s WHERE s.character_id = c.id AND s.skill LIKE " + pskill + " ESCAPE '\\')")
            parameters.Add(pskill, term)
            let ptalent = nextParam ()
            likes.Add("EXISTS (SELECT 1 FROM character_talents t WHERE t.character_id = c.id AND t.talent LIKE " + ptalent + " ESCAPE '\\')")
            parameters.Add(ptalent, term)
            clauses.Add("(" + String.concat " OR " (likes |> Seq.toList) + ")")
        if not (String.IsNullOrEmpty faction) then
            let pname = nextParam ()
            clauses.Add("c.faction = " + pname)
            parameters.Add(pname, box faction)
        let where =
            if clauses.Count > 0 then
                "WHERE " + String.concat " AND " (clauses |> Seq.toList)
            else ""
        let sql =
            "SELECT * FROM characters c " + where +
            " ORDER BY c.updated_at DESC, c.id DESC"
        use con = connect ()
        let rows = queryAll con sql (parameters |> Seq.toList)
        let result = JsonArray()
        for row in rows do
            result.Add(addCareersList row)
        result

    /// Every archived character, newest first.
    let list () : JsonArray = queryCharacters "" ""

    /// Archived characters matching a search term and/or an exact faction.
    let search (term: string) (faction: string) : JsonArray =
        queryCharacters term faction

    /// One archived character: the row, its skills/talents and parsed JSON.
    let get (characterId: int) : JsonObject =
        use con = connect ()
        let row =
            queryOne con "SELECT * FROM characters WHERE id = $id;" [ "$id", box characterId ]
            |> Option.defaultWith (fun () ->
                decisionError $"No archived character with id {characterId}.")
        let skillsRows =
            queryAll con
                "SELECT skill, expertise, focus, signature FROM character_skills WHERE character_id = $id ORDER BY skill;"
                [ "$id", box characterId ]
        let talentRows =
            queryAll con
                "SELECT talent FROM character_talents WHERE character_id = $id ORDER BY talent;"
                [ "$id", box characterId ]
        let talents = JsonArray()
        talentRows
        |> List.iter (fun t ->
            match t.["talent"] with
            | null -> ()
            | v -> talents.Add(v.DeepClone()))
        row.["skills"] <- jsonArrayOf skillsRows
        row.["talents"] <- talents
        addCareersList row |> ignore
        let jsonText = Tables.getString "json" row
        match parseJsonText jsonText with
        | null ->
            decisionError $"Archived character {characterId} has unreadable data."
        | parsed -> row.["json_data"] <- parsed
        row

    /// Faction names offered by the archive search filter.
    let factionFilter () : string list =
        Tables.factions ()
        |> Seq.choose (fun item ->
            match item with
            | :? JsonObject as f -> Some (Tables.getString "name" f)
            | _ -> None)
        |> Seq.toList

    // ------------------------------------------------------------------
    // Editing and deleting
    // ------------------------------------------------------------------

    /// Edit an archived character's editable columns. The mirrored fields are
    /// also written back into the stored JSON export. Unknown fields are
    /// refused; integer fields must parse as integers. Returns the updated row.
    let update (characterId: int) (fields: Map<string, string>) : JsonObject =
        let unknown =
            fields
            |> Map.toList
            |> List.map fst
            |> List.filter (fun k -> not (List.contains k editableFields))
        if not (List.isEmpty unknown) then
            let joined = String.concat ", " (List.sort unknown)
            decisionError $"Not editable: {joined}"
        // validated values: text stays string, int fields parse to int
        let values = ResizeArray<string * obj>()
        for key in editableText do
            match Map.tryFind key fields with
            | Some v -> values.Add(key, box (v.Trim()))
            | None -> ()
        for key in editableInt do
            match Map.tryFind key fields with
            | Some v ->
                match Int32.TryParse(v.Trim()) with
                | true, i -> values.Add(key, box i)
                | false, _ -> decisionError $"{key} must be a number."
            | None -> ()
        if values.Count = 0 then
            decisionError "Nothing to update."
        // an empty name becomes "Unnamed"
        let values =
            values
            |> Seq.toList
            |> List.map (fun (k, v) ->
                if k = "name" && String.IsNullOrEmpty(string v) then k, box "Unnamed"
                else k, v)
        use con = connect ()
        use tx = con.BeginTransaction()
        let row =
            queryOne con "SELECT * FROM characters WHERE id = $id;" [ "$id", box characterId ]
            |> Option.defaultWith (fun () ->
                decisionError $"No archived character with id {characterId}.")
        // mirror the edited fields back into the stored JSON export
        let payload =
            match parseJsonText (Tables.getString "json" row) with
            | :? JsonObject as p -> p
            | _ -> JsonObject()
        let characterObj =
            match payload.["character"] with
            | :? JsonObject as c -> c
            | _ ->
                let c = JsonObject()
                payload.["character"] <- c
                c
        for key in mirroredInJson do
            match values |> List.tryFind (fun (k, _) -> k = key) with
            | Some (_, v) ->
                characterObj.[key] <- jsonNodeOfValue v
            | None -> ()
        let assignments =
            values
            |> List.map (fun (k, _) -> k + " = $" + k)
            |> String.concat ", "
        let sql =
            "UPDATE characters SET " + assignments +
            ", json = $json, updated_at = $updated_at WHERE id = $id;"
        use cmd = con.CreateCommand()
        cmd.Transaction <- tx
        cmd.CommandText <- sql
        values |> List.iter (fun (k, v) -> addParam cmd ("$" + k) v)
        addParam cmd "$json" (box (payload.ToJsonString()))
        addParam cmd "$updated_at" (box (now ()))
        addParam cmd "$id" (box characterId)
        cmd.ExecuteNonQuery() |> ignore
        tx.Commit()
        get characterId

    /// Remove an archived character (skills/talents cascade).
    let delete (characterId: int) : unit =
        use con = connect ()
        use tx = con.BeginTransaction()
        let affected =
            execute con tx "DELETE FROM characters WHERE id = $id;" [ "$id", box characterId ]
        if affected = 0 then
            decisionError $"No archived character with id {characterId}."
        tx.Commit()

    /// Overlay the archived columns onto a rebuilt character. Lifepath.fromDict
    /// replays the recorded history, reproducing the values the character had
    /// when archived; the editable columns may have changed since (via update),
    /// so the non-null mirrored fields are applied on top. Pure.
    let applyArchiveColumns (c: Character) (row: JsonObject) : Character =
        let overlayOptStr (key: string) (current: string option) : string option =
            match row.[key] with
            | null -> current
            | :? JsonValue as v ->
                match v.TryGetValue<string>() with
                | true, s -> Some s
                | false, _ -> current
            | _ -> current
        let overlayStr (key: string) (current: string) : string =
            match row.[key] with
            | :? JsonValue as v ->
                match v.TryGetValue<string>() with
                | true, s -> s
                | false, _ -> current
            | _ -> current
        let overlayInt (key: string) (current: int) : int =
            match row.[key] with
            | :? JsonValue as v ->
                match v.TryGetValue<int>() with
                | true, i -> i
                | false, _ -> current
            | _ -> current
        { c with
            name = overlayStr "name" c.name
            faction = overlayOptStr "faction" c.faction
            affiliation = overlayOptStr "affiliation" c.affiliation
            heritage = overlayOptStr "heritage" c.heritage
            socialStatus = overlayOptStr "social_status" c.socialStatus
            education = overlayOptStr "education" c.education
            environment = overlayOptStr "environment" c.environment
            age = overlayInt "age" c.age
            lifePoints = overlayInt "life_points" c.lifePoints
            chroniclePoints = overlayInt "chronicle_points" c.chroniclePoints
            earningsRating = overlayInt "earnings_rating" c.earningsRating
            iconicCareer = overlayOptStr "iconic_career" c.iconicCareer }

    // ------------------------------------------------------------------
    // Visualisation
    // ------------------------------------------------------------------

    /// Aggregate figures for the archive statistics page. Counts come from SQL;
    /// the attribute averages and career counts are computed from the stored
    /// JSON exports (the archive is a local, small dataset).
    let stats () : JsonObject =
        use con = connect ()
        let total =
            queryOne con "SELECT COUNT(*) AS n FROM characters;" []
            |> Option.map (fun r -> Tables.getInt "n" r)
            |> Option.defaultValue 0
        let readPairs (sql: string) : (string * int) list =
            queryAll con sql []
            |> List.map (fun r -> Tables.getString "name" r, Tables.getInt "n" r)
        let byFaction =
            readPairs "SELECT COALESCE(faction, '(none)') AS name, COUNT(*) AS n FROM characters GROUP BY faction ORDER BY n DESC, name;"
        let byStatus =
            readPairs "SELECT COALESCE(social_status, '(none)') AS name, COUNT(*) AS n FROM characters GROUP BY social_status ORDER BY n DESC, name;"
        let topSkills =
            queryAll con
                "SELECT skill AS name, COUNT(*) AS n, ROUND(AVG(expertise + focus), 2) AS avg_rank FROM character_skills GROUP BY skill ORDER BY n DESC, name LIMIT 12;"
                []
            |> List.map (fun r ->
                let avgRank =
                    match r.["avg_rank"] with
                    | :? JsonValue as v ->
                        match v.TryGetValue<double>() with
                        | true, d -> d
                        | false, _ -> 0.0
                    | _ -> 0.0
                Tables.getString "name" r, Tables.getInt "n" r, avgRank)
        let topTalents =
            readPairs "SELECT talent AS name, COUNT(*) AS n FROM character_talents GROUP BY talent ORDER BY n DESC, name LIMIT 12;"
        // careers and attributes come from the stored JSON exports
        let allRows = queryAll con "SELECT careers, json, age FROM characters;" []
        let careersCounts = System.Collections.Generic.Dictionary<string, int>()
        let ages = ResizeArray<int>()
        let attributeNames =
            Tables.attributes ()
            |> Seq.choose (fun item ->
                match item with
                | :? JsonObject as a -> Some (Tables.getString "name" a)
                | _ -> None)
            |> Seq.toList
        let attributeSums = System.Collections.Generic.Dictionary<string, int>()
        attributeNames |> List.iter (fun n -> attributeSums.[n] <- 0)
        for r in allRows do
            ages.Add(Tables.getInt "age" r)
            // careers
            match parseJsonText (Tables.getString "careers" r) with
            | :? JsonArray as arr ->
                for entry in arr do
                    match entry with
                    | :? JsonValue as v ->
                        match v.TryGetValue<string>() with
                        | true, career ->
                            let count = if careersCounts.ContainsKey(career) then careersCounts.[career] else 0
                            careersCounts.[career] <- count + 1
                        | false, _ -> ()
                    | _ -> ()
            | _ -> ()
            // attributes
            match parseJsonText (Tables.getString "json" r) with
            | :? JsonObject as payload ->
                match payload.["character"] with
                | :? JsonObject as characterObj ->
                    match characterObj.["attributes"] with
                    | :? JsonObject as attrs ->
                        for name in attributeNames do
                            let v = Tables.getInt name attrs
                            attributeSums.[name] <- attributeSums.[name] + v
                    | _ -> ()
                | _ -> ()
            | _ -> ()
        let topCareers =
            careersCounts
            |> Seq.map (fun kvp -> kvp.Key, kvp.Value)
            |> Seq.sortBy (fun (name, n) -> (-n, name))
            |> Seq.truncate 12
            |> Seq.toList
        let ageBands =
            let bands =
                [ "< 20", (fun a -> a < 20)
                  "20-29", (fun a -> 20 <= a && a < 30)
                  "30-39", (fun a -> 30 <= a && a < 40)
                  "40-49", (fun a -> 40 <= a && a < 50)
                  "50+", (fun a -> a >= 50) ]
            bands
            |> List.map (fun (label, pred) ->
                label, ages |> Seq.filter pred |> Seq.length)
        let avgAttributes =
            attributeNames
            |> List.map (fun name ->
                let avg =
                    if total > 0 then
                        Math.Round(float attributeSums.[name] / float total, 2)
                    else 0.0
                name, avg)
        let avgAge =
            if ages.Count > 0 then
                Math.Round(ages |> Seq.averageBy float, 1)
            else 0.0
        // build the result object
        let obj = JsonObject()
        obj.["total"] <- JsonBuild.intNode total
        let pairsNode (pairs: (string * int) list) : JsonNode =
            let arr = JsonArray()
            pairs
            |> List.iter (fun (name, n) ->
                let pair = JsonArray()
                pair.Add(JsonBuild.strNode name)
                pair.Add(JsonBuild.intNode n)
                arr.Add(pair))
            arr :> JsonNode
        obj.["by_faction"] <- pairsNode byFaction
        obj.["by_status"] <- pairsNode byStatus
        obj.["age_bands"] <- pairsNode ageBands
        let topSkillsNode = JsonArray()
        topSkills
        |> List.iter (fun (name, n, avgRank) ->
            let triple = JsonArray()
            triple.Add(JsonBuild.strNode name)
            triple.Add(JsonBuild.intNode n)
            triple.Add(JsonValue.Create(avgRank) :> JsonNode)
            topSkillsNode.Add(triple))
        obj.["top_skills"] <- topSkillsNode
        obj.["top_talents"] <- pairsNode topTalents
        obj.["top_careers"] <- pairsNode topCareers
        let avgAttrNode = JsonArray()
        avgAttributes
        |> List.iter (fun (name, avg) ->
            let pair = JsonArray()
            pair.Add(JsonBuild.strNode name)
            pair.Add(JsonValue.Create(avg) :> JsonNode)
            avgAttrNode.Add(pair))
        obj.["avg_attributes"] <- avgAttrNode
        obj.["avg_age"] <- JsonValue.Create(avgAge) :> JsonNode
        obj
