namespace MC3.Engine.Decisions

open System.Text.Json.Nodes
open MC3.Engine

/// <summary>
/// The Luna &amp; Freelancers career replacements (Luna &amp; Freelancers source
/// book, pp. 72-73 and 109-110). (Port of career_luna.py.)
///
/// Luna offers alternative careers in place of core ones: a character who rolls
/// or picks a replaced career may take a Luna career instead of it. Unlike the
/// Cartel, taking a Luna career does not set an affiliation — Luna is a
/// location, not an organisation the character joins.
/// </summary>
module CareerLuna =

    /// Rolled core career -> the list of Luna careers that may replace it.
    let private table () : JsonObject = Tables.careerVariantsLuna ()

    /// The Luna entries of a career result, when it has any.
    let replacements (result: JsonObject option) : JsonObject list =
        match result with
        | None -> []
        | Some res ->
            let offered =
                match res.["luna_variant"] with
                | :? JsonArray as arr -> arr.Count > 0
                | _ -> false
            if not offered then []
            else
                match table().[Tables.getString "career" res] with
                | :? JsonArray as arr ->
                    arr
                    |> Seq.choose (fun item ->
                        match item with
                        | :? JsonObject as o -> Some o
                        | _ -> None)
                    |> Seq.toList
                | _ -> []

    /// Offer the replacement on a rolled career. The swap is the player's
    /// decision, so the rolled row stays in the result until applied.
    let offer (resolved: JsonObject) : unit =
        match table().[Tables.getString "career" resolved] with
        | :? JsonArray as arr when arr.Count > 0 ->
            let names = JsonArray()
            for item in arr do
                match item with
                | :? JsonObject as e -> names.Add(JsonBuild.strNode (Tables.getString "career" e))
                | _ -> ()
            resolved.["luna_variant"] <- names
        | _ -> ()

    /// The choice between the rolled career and its Luna replacements.
    let choiceSpecs (result: JsonObject option) : ChoiceSpec list =
        let entries = replacements result
        if List.isEmpty entries then []
        else
            let res = result.Value
            let career = Tables.getString "career" res
            let names = entries |> List.map (fun e -> Tables.getString "career" e)
            let joined = String.concat " or " names
            [{ Choices.defaultSpec with
                name = "luna_career"
                label = $"Luna replacement: {joined} in place of {career}"
                kind = ChoiceKind.Select
                count = Some 1
                options = career :: names }]

    /// The replacements' `key` skills, so both careers' are offered.
    let skills (result: JsonObject option) (key: string) : string list =
        ([], replacements result)
        ||> List.fold (fun acc entry ->
            match entry.["block"] with
            | :? JsonObject as block ->
                (acc, CareerTables.rowSkills block key)
                ||> List.fold (fun acc' s ->
                    if List.contains s acc' then acc' else acc' @ [ s ])
            | _ -> acc)

    /// A later career phase continuing a Luna career.
    ///
    /// The Continue option names the previous career, which is not in the
    /// birth faction's career tables: the slot the Luna career replaced
    /// provides the column and roll.
    let continuation (character: Character) (optionId: string) : JsonObject option =
        if not (optionId.StartsWith("continue|")) then None
        else
            let name = optionId.Substring("continue|".Length)
            table()
            |> Seq.tryPick (fun kvp ->
                match kvp.Value with
                | :? JsonArray as entries ->
                    entries
                    |> Seq.tryPick (fun item ->
                        match item with
                        | :? JsonObject as e when Tables.getString "career" e = name ->
                            let column, row = CareerTables.careerRow kvp.Key character.faction
                            let result = JsonObject()
                            result.["column"] <- JsonBuild.strNode column
                            result.["roll"] <-
                                row.["roll"] |> Option.ofObj
                                |> Option.map (fun n -> n.DeepClone()) |> Option.toObj
                            result.["career"] <- JsonBuild.strNode name
                            result.["data"] <-
                                match e.["block"] with
                                | :? JsonObject as block -> CareerTables.copyWithCareer block name
                                | _ -> JsonObject()
                            result.["continue"] <- JsonBuild.boolNode true
                            Some result
                        | _ -> None)
                | _ -> None)

    /// The career row to apply: the Luna block if the player takes it.
    ///
    /// Both careers are offered on one form, so the elective and talent
    /// choices may name either one; the adopted career decides what is
    /// trained. Returns the new character and the row to apply (pure).
    let adopt (character: Character) (result: JsonObject) (row: JsonObject) (choices: ChoiceMap) : Character * JsonObject =
        let entries = replacements (Some result)
        if List.isEmpty entries then
            character, row
        else
            let career = Tables.getString "career" result
            let chosen =
                match Map.tryFind "luna_career" choices with
                | Some (ChoiceAnswer.Text s) when not (System.String.IsNullOrEmpty s) -> s
                | _ -> career
            let names = career :: (entries |> List.map (fun e -> Tables.getString "career" e))
            if not (List.contains chosen names) then
                decisionError $"Invalid Luna career: {chosen}"
            if chosen = career then
                character, row
            else
                let entry = entries |> List.find (fun e -> Tables.getString "career" e = chosen)
                let source =
                    CareerTables.tryGetString "source" entry
                    |> Option.defaultValue "Luna & Freelancers"
                let c' = Character.log $"Luna career: {chosen} in place of {career} ({source})" character
                let adopted =
                    match entry.["block"] with
                    | :? JsonObject as block -> CareerTables.copyWithCareer block chosen
                    | _ -> JsonObject()
                c', adopted
