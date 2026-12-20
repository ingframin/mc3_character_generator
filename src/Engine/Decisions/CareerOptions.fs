namespace MC3.Engine.Decisions

open System.Text.Json.Nodes
open MC3.Engine

/// <summary>
/// Option lists for the primary career decision. (Port of career_options.py.)
///
/// The options offered before a career is rolled/picked. Bauhaus lifelong
/// employment restricts later phases; a first-career Criminal Record (Capitol)
/// restricts to Columns A/B. The Heretic's own adjustments arrive through the
/// CareerHooks.hereticCareerOptions hook (Heretic.fs, ported separately).
/// </summary>
module CareerOptions =

    /// The column-roll options (roll 1d6 on a column for one Life point).
    let private columnRollOptions (columns: string list) : OptionItem list =
        columns
        |> List.map (fun col ->
            { id = col
              label = $"Roll on Column {col}"
              lp = 1
              action = "roll"
              note = None })

    /// All career rows from the given columns as pick options, deduplicated by
    /// name, skipping the placeholder meta rows and anything the `excluded`
    /// predicate rejects.
    let private tableOptions
        (character: Character)
        (columns: string list)
        (excluded: (string -> bool) option)
        (dishonourPricing: bool)
        (freeCriminal: bool) : OptionItem list =
        let costs = [ "A", 1; "B", 1; "C", 2; "D", 2 ]
        let out = ResizeArray<OptionItem>()
        let seen = System.Collections.Generic.HashSet<string>()
        for (col, cost) in costs do
            if List.contains col columns then
                for item in CareerTables.careerRows col character.faction do
                    match item with
                    | :? JsonObject as row ->
                        let name = Tables.getString "career" row
                        if name = "Pick result from Column A" || name = "Roll on Column B" then
                            ()
                        elif excluded |> Option.exists (fun ex -> ex name) then
                            ()
                        elif seen.Contains(name) then
                            ()
                        else
                            seen.Add(name) |> ignore
                            let mutable lp = cost
                            let mutable label = name
                            if dishonourPricing && List.contains name character.mishima.dishonouredCareers then
                                lp <- lp + 2
                                label <- label + " (Dishonoured: +2 LP, -1 Earnings)"
                            if freeCriminal && (name = "Criminal" || name.StartsWith("Military")) then
                                lp <- 0
                            if freeCriminal && lp = 0 then
                                label <- label + " (free: Criminal Record)"
                            out.Add({ id = $"{col}|{name}"
                                      label = label
                                      lp = lp
                                      action = "pick"
                                      note = None })
                    | _ -> ()
        List.ofSeq out

    /// The options while Bauhaus lifelong employment locks the character into
    /// continuing his current career.
    let private bauhausLockedOptions (character: Character) (prev: string) (hadUnemp: bool) : OptionItem list =
        let out = ResizeArray<OptionItem>()
        out.Add({ id = $"continue|{prev}"
                  label = $"Continue: {prev} (gains one Promotion)"
                  lp = 0
                  action = "pick"
                  note = None })
        if not hadUnemp then
            let label =
                if character.socialStatus <> Some "Thrall" then "Unemployed (Bauhaus Unemployment Table)"
                else "Unemployed (normal career)"
            out.Add({ id = "A|Unemployed"
                      label = label
                      lp = 0
                      action = "pick"
                      note = None })
        match character.bauhaus.reserves with
        | Some _ ->
            out.Add({ id = "free|Military (basic)"
                      label = "Military (basic) (free: Reservist)"
                      lp = 0
                      action = "pick"
                      note = None })
        | None -> ()
        CareerHooks.hereticCareerOptions character (List.ofSeq out)

    let private bauhausOptions (phase: int) (character: Character) : OptionItem list =
        let hadUnemp = CareerRules.BauhausEmployment.hadUnemployment character
        if CareerRules.BauhausEmployment.locked character then
            let prev = CareerRules.BauhausEmployment.prevCareer character |> Option.defaultValue ""
            bauhausLockedOptions character prev hadUnemp
        else
            // fired, or unemployed as the first phase (no career to return
            // to): the full career table is available again, minus a second
            // unemployment phase
            let out = ResizeArray<OptionItem>()
            if not hadUnemp then
                out.AddRange(columnRollOptions [ "C"; "D" ])
            let excluded : (string -> bool) option =
                if hadUnemp then Some (fun name -> name = "Unemployed") else None
            out.AddRange(tableOptions character [ "A"; "B"; "C"; "D" ] excluded false false)
            CareerHooks.hereticCareerOptions character (List.ofSeq out)

    /// The full career table plus free education careers. With a Criminal
    /// Record on the first career (Capitol): only Columns A/B, never police or
    /// corporate executive, Criminal/Military are free.
    let private standardOptions (phase: int) (character: Character) : OptionItem list =
        let criminalFirst = character.capitol.criminalRecord && List.isEmpty character.careers
        let out = ResizeArray<OptionItem>()
        if not criminalFirst then
            out.AddRange(columnRollOptions [ "C"; "D" ])
        let columns = if criminalFirst then [ "A"; "B" ] else [ "A"; "B"; "C"; "D" ]
        let excluded : (string -> bool) option =
            if criminalFirst then
                Some (fun (name: string) -> name.StartsWith("Police") || name = "Corporate Executive")
            else None
        out.AddRange(tableOptions character columns excluded true criminalFirst)
        if phase <= 2 then
            for entry in character.freeCareers do
                for name in CareerTables.freeCareerNames entry do
                    out.Add({ id = $"free|{name}"
                              label = $"{name} (free career from education)"
                              lp = 0
                              action = "pick"
                              note = None })
        CareerHooks.hereticCareerOptions character (List.ofSeq out)

    /// Free-method filters: a Brotherhood character may not pick a forbidden
    /// career (in rolled play the substitution re-rolls it, which the free
    /// method never does).
    let private freeFilters (character: Character) (options: OptionItem list) : OptionItem list =
        if character.faction <> Some "Brotherhood" && character.affiliation <> Some "Brotherhood" then
            options
        else
            let substitutions =
                match Tables.careerVariantsBrotherhood().["substitutions"] with
                | :? JsonObject as s -> s
                | _ -> JsonObject()
            let forbidden =
                substitutions
                |> Seq.choose (fun kvp ->
                    match kvp.Value with
                    | :? JsonObject as entry ->
                        match CareerTables.tryGetBool "forbidden" entry with
                        | Some true -> Some kvp.Key
                        | _ -> None
                    | _ -> None)
                |> Seq.toList
            if List.isEmpty forbidden then
                options
            else
                options
                |> List.filter (fun o ->
                    let name = CareerTables.afterFirstPipe o.id
                    CareerTables.matchCareerKey forbidden name |> Option.isNone)

    /// The options offered before a career is rolled/picked, for the phase.
    let forCharacter (phase: int) (character: Character) : OptionItem list =
        let out =
            if character.faction = Some "Bauhaus" && not (List.isEmpty character.careers) then
                bauhausOptions phase character
            else
                standardOptions phase character
        if character.free then
            freeFilters character out
        else
            out
