namespace MC3.Engine

open System.Text.Json.Nodes
open System.Text.RegularExpressions

/// <summary>
/// Talent trees: eligibility, prerequisites and the duplicate-award rule.
///
/// Talent rules are a separate concern from the character sheet: they read the
/// talent trees from the tables and answer "which talents may this character
/// take now?" and "what does a second award of the same talent become?".
///
/// A talent prerequisite is either a skill rank ("Acrobatics Expertise 1") or
/// another talent's name; this module's prereqMet is that narrow check, distinct
/// from the iconic-career prerequisite registry in Prerequisites.fs.
/// </summary>
module Talents =

    // ------------------------------------------------------------------
    // JSON navigation helpers
    // ------------------------------------------------------------------

    /// The talent rows of a tree or aspect row (its "talents" array).
    let private talentRowsOf (container: JsonObject) : JsonObject list =
        match container.["talents"] with
        | :? JsonArray as arr ->
            arr
            |> Seq.choose (fun item ->
                match item with
                | :? JsonObject as o -> Some o
                | _ -> None)
            |> Seq.toList
        | _ -> []

    /// Every Aspect of the Art row.
    let private aspectRows () : JsonObject list =
        match Tables.aspects().["aspects"] with
        | :? JsonArray as arr ->
            arr
            |> Seq.choose (fun item ->
                match item with
                | :? JsonObject as o -> Some o
                | _ -> None)
            |> Seq.toList
        | _ -> []

    let private talentName (talent: JsonObject) : string = Tables.getString "name" talent

    let private talentPrereqs (talent: JsonObject) : string list =
        Tables.getStringList "prerequisite" talent

    /// A talent prerequisite is either a skill rank or another talent.
    let prereqMet (c: Character) (prereq: string) : bool =
        let text = prereq.Trim()
        let skillMatch =
            Tables.skillNames
            |> Set.toList
            |> List.tryFind (fun s -> text.StartsWith($"{s} Expertise"))
        match skillMatch with
        | Some s ->
            let token = $"{s} Expertise"
            let rest = text.Substring(token.Length).Trim()
            let rank = if System.String.IsNullOrEmpty rest then 1 else int rest
            (Character.skill s c).expertise >= rank
        | None -> List.contains text c.talents

    // ------------------------------------------------------------------
    // Aspects of the Art (Brotherhood): per-Aspect talent trees
    // ------------------------------------------------------------------

    /// The talent entries of one Aspect of the Art.
    let aspectTree (aspectName: string) : JsonObject list =
        match Tables.aspectByName (Some aspectName) with
        | Some aspect -> talentRowsOf aspect
        | None -> []

    /// The Aspect a talent belongs to, if it is an Aspect talent.
    let aspectOfTalent (name: string) : string option =
        aspectRows ()
        |> List.tryPick (fun aspect ->
            if talentRowsOf aspect |> List.exists (fun t -> talentName t = name) then
                Some (Tables.getString "name" aspect)
            else None)

    let allAspectTalentNames () : string list =
        aspectRows ()
        |> List.collect (fun a -> talentRowsOf a |> List.map talentName)

    /// Whether the character may study every Aspect (no single-Aspect lock):
    /// the core Mystic iconic career, and the source book's Mystic careers,
    /// whose entries note they are 'not limited to one' Aspect.
    let private mysticIconic (c: Character) : bool =
        match c.iconicCareer with
        | None -> false
        | Some iconic ->
            if iconic = "Mystic" then true
            else
                let career =
                    Tables.iconicCareers ()
                    |> List.tryFind (fun row -> Tables.getString "career" row = iconic)
                match career with
                | Some row -> (Tables.getString "special" row).Contains("not limited to one")
                | None -> false

    let private aspectTalentEntry (name: string) : JsonObject option =
        aspectRows ()
        |> List.tryPick (fun aspect ->
            talentRowsOf aspect |> List.tryFind (fun t -> talentName t = name))

    /// The Aspect talents this character may take now.
    let artTalents (c: Character) : string list =
        let state = c.brotherhood
        if state.artForbidden then []
        elif not (List.contains "Mystic" c.talents) then []
        else
            let names =
                if mysticIconic c then allAspectTalentNames ()
                elif state.aspectLocked then
                    match state.aspect with
                    | None -> [] // must choose an Aspect first
                    | Some a -> aspectTree a |> List.map talentName
                else allAspectTalentNames ()
            names
            |> List.filter (fun name -> not (List.contains name c.talents))
            |> List.filter (fun name ->
                match aspectTalentEntry name with
                | Some entry ->
                    talentPrereqs entry |> List.forall (fun p -> prereqMet c p)
                | None -> false)

    /// The talent tree (skill, talents) a talent belongs to, if any.
    let treeOf (name: string) : (string * JsonObject list) option =
        let inSkillTree =
            Tables.talents ()
            |> Seq.tryPick (fun item ->
                match item with
                | :? JsonObject as tree ->
                    let talents = talentRowsOf tree
                    if talents |> List.exists (fun t -> talentName t = name) then
                        Some (Tables.getString "skill" tree, talents)
                    else None
                | _ -> None)
        match inSkillTree with
        | Some found -> Some found
        | None ->
            match aspectOfTalent name with
            | Some aspectName -> Some (aspectName, aspectTree aspectName)
            | None -> None

    /// The talents of a skill's tree whose prerequisites the character meets.
    ///
    /// For Mysticism, the Aspect of the Art talents are included (Brotherhood:
    /// "Mysticism talents include Arts talents"). A Brother locked to a single
    /// Aspect draws only from that Aspect's tree, not the generic Mysticism one.
    let eligible (c: Character) (skillName: string) : string list =
        let tree =
            Tables.talents ()
            |> Seq.tryPick (fun item ->
                match item with
                | :? JsonObject as row when Tables.getString "skill" row = skillName -> Some row
                | _ -> None)
        match tree with
        | None -> []
        | Some t ->
            let generic =
                talentRowsOf t
                |> List.filter (fun talent ->
                    talentPrereqs talent |> List.forall (fun p -> prereqMet c p))
                |> List.map talentName
            if skillName <> "Mysticism" then generic
            else
                let state = c.brotherhood
                if state.artForbidden || not (List.contains "Mystic" c.talents) then generic
                else
                    let art = artTalents c
                    if state.aspectLocked && state.aspect.IsSome && not (mysticIconic c) then
                        // locked to one Aspect: only that Aspect's tree is available
                        art
                    else
                        generic @ (art |> List.filter (fun n -> not (List.contains n generic)))

    /// Fix the character's Aspect when he learns his first Aspect talent.
    let private lockAspect (c: Character) (talentName: string) : Character =
        match aspectOfTalent talentName with
        | None -> c
        | Some aspectName ->
            if mysticIconic c then c
            elif c.brotherhood.aspect.IsNone then Character.chooseAspect aspectName c
            else c

    /// Award a talent; a duplicate award takes the next higher talent in the
    /// tree instead (book rule for repeated talents).
    ///
    /// The first Aspect of the Art talent a Brother learns fixes his Aspect for
    /// the rest of his life (Brotherhood sourcebook), unless he is a Mystic.
    let gain (c: Character) (name: string) : Character =
        if not (List.contains name c.talents) then
            let c' = { c with talents = c.talents @ [name] }
            lockAspect c' name
        else
            match treeOf name with
            | None ->
                { c with notes = c.notes @ [ $"Talent {name} already known (no tree to upgrade)" ] }
            | Some (_, talents) ->
                let names = talents |> List.map talentName
                let index = names |> List.findIndex ((=) name)
                let higher = names |> List.skip (index + 1)
                match higher |> List.tryFind (fun n -> not (List.contains n c.talents)) with
                | Some next ->
                    let c' = { c with talents = c.talents @ [next] }
                    lockAspect c' next
                | None ->
                    { c with notes = c.notes @ [ $"Talent {name} already known (tree exhausted)" ] }

    // ------------------------------------------------------------------
    // Talent text of career and education blocks
    // ------------------------------------------------------------------

    /// Talent fields are sometimes a list of strings, sometimes one string.
    let asText (value: JsonNode) : string =
        match value with
        | null -> ""
        | :? JsonArray as arr ->
            arr |> Seq.map JsonBuild.valueText |> String.concat " "
        | _ -> JsonBuild.valueText value

    let private wordNumbers = Map.ofList [ "one", 1; "two", 2; "three", 3 ]

    let private countedTalentsRegex =
        Regex(@"([0-9]+|one|two|three)\s+(?:\w+\s+)?talents?\b", RegexOptions.IgnoreCase)

    let private talentsFromRegex =
        Regex(@"\b(one|two|three)\s+from\b", RegexOptions.IgnoreCase)

    /// How many talents a career or education block awards, parsed from its
    /// text ("two talents", "one from ...", "Instead of talents").
    let talentAwards (talentsText: JsonNode) : int =
        let text = asText talentsText
        if text.Contains("Instead of talents") then
            0
        else
            let counted =
                countedTalentsRegex.Matches(text)
                |> Seq.sumBy (fun m ->
                    let word = m.Groups.[1].Value.ToLowerInvariant()
                    if System.Char.IsDigit(word.[0]) then int word
                    else wordNumbers.[word])
            let from =
                talentsFromRegex.Matches(text)
                |> Seq.sumBy (fun m -> wordNumbers.[m.Groups.[1].Value.ToLowerInvariant()])
            let total = counted + from
            if total = 0 && text.ToLowerInvariant().Contains("talent") then 1
            else total
