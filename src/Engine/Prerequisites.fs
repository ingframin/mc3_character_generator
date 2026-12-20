namespace MC3.Engine

open System.Text.RegularExpressions

/// <summary>
/// Iconic career prerequisites, evaluated against the character.
///
/// Prerequisites are written as text in the career tables ("Samurai (Low
/// Shareholder)", "Fame 3+", "Resolve Expertise 2", "Any of Pilgrim, Criminal
/// Record"). They are matched in order: the first rule whose pattern matches
/// decides the answer, and the last-resort rules are deliberately at the bottom.
///
/// Adding a prerequisite form means adding one rule; the order in the rules
/// list is the matching order.
///
/// This registry (for iconic careers) is distinct from Talents.prereqMet, which
/// checks the narrow talent-tree forms ("Skill Expertise N" or a talent name).
/// </summary>
module Prerequisites =

    /// A prerequisite form: when it matches, and what it requires.
    type Rule = {
        matches: string -> bool
        resolves: Character -> string -> bool
    }

    /// A faction book prerequisite that names a faction directly.
    let factions : string list =
        [ "Mishima"; "Capitol"; "Bauhaus"; "Imperial"; "Cybertronic"; "Whitestar"
          "Brotherhood"; "Cartel"; "Dark Soul" ]

    // ------------------------------------------------------------------
    // Prerequisite form patterns
    //
    // Python's re.match anchors at the start of the string, so the patterns
    // that lack an explicit ^ carry one here; re.search (Expertise) does not.
    // ------------------------------------------------------------------

    let private samuraiTierRegex = Regex("^Samurai \\((Low|High) Shareholder\\)")
    let private fameRegex = Regex("^Fame (\\d+)\\+")
    let private expertiseRegex = Regex("Expertise\\s*([0-9]+)")
    let private cybertronicColumnRegex =
        Regex("^(?:(LAJ|ETP|ABC|FEF|ARD|EPD|CRI|EDA|MCR|IES|APH) )?(AEM|RDM|SWI)(?: (VAC|TIFF))?(?: only)?$")
    let private clanRegex = Regex("^Clan (.+)$")
    let private hereticOfRegex = Regex("^Heretic of (.+)$")
    let private educationFieldRegex =
        Regex("^(Law|Medical|Business|Military|Science|Liberal Arts) education$")
    let private careerNameRegex = Regex("^(.+?) (?:Primary )?[Cc]areer$")

    // ------------------------------------------------------------------
    // Match-predicate builders
    // ------------------------------------------------------------------

    let private equals (patterns: string list) : string -> bool =
        fun prereq -> List.contains prereq patterns

    let private contains (text: string) : string -> bool =
        fun prereq -> prereq.Contains(text)

    let private matchesRegex (regex: Regex) : string -> bool =
        fun prereq -> regex.IsMatch(prereq)

    // ------------------------------------------------------------------
    // Rule resolvers (the checks themselves)
    // ------------------------------------------------------------------

    /// Born into the faction, or (for the organisation books) joined it.
    /// A trailing ' only' ('Brotherhood only') is the book's wording for the
    /// same membership check, not a different prerequisite.
    let private factionIs (c: Character) (prereq: string) : bool =
        let name =
            if prereq.EndsWith(" only") then
                prereq.Substring(0, prereq.Length - " only".Length)
            else prereq
        c.faction = Some name || c.affiliation = Some name

    let private isMystic (c: Character) (_: string) : bool =
        List.contains "Mystic" c.talents

    let private samuraiTier (c: Character) (prereq: string) : bool =
        let m = samuraiTierRegex.Match(prereq)
        let status = $"Samurai ({m.Groups.[1].Value} Shareholder)"
        let needed = Status.rankOf (Some "Mishima") (Some status)
        Character.caste c = Some "samurai" && Character.statusRank c >= needed

    let private militaryOrPoliceCareer (c: Character) (_: string) : bool =
        c.careers
        |> List.exists (fun career ->
            career.StartsWith("Military") || career.StartsWith("Police"))

    let private militaryCareer (c: Character) (_: string) : bool =
        c.careers |> List.exists (fun career -> career.StartsWith("Military"))

    let private ruralCareer (c: Character) (_: string) : bool =
        c.careers
        |> List.exists (fun career ->
            career.StartsWith("Farmer") || career.StartsWith("Rural"))

    /// 'Military or Rural career': the Dark Eden Stosszahn Rider.
    let private militaryOrRuralCareer (c: Character) (prereq: string) : bool =
        militaryCareer c prereq || ruralCareer c prereq

    let private fromMercury (c: Character) (_: string) : bool =
        // Mercury is a Heritage Hotspot location in the Capitol book
        c.environment = Some "Heritage Hotspot"

    let private fame (c: Character) (prereq: string) : bool =
        let m = fameRegex.Match(prereq)
        c.capitol.fame >= int m.Groups.[1].Value

    let private statusAtLeast (c: Character) (prereq: string) : bool =
        let needed =
            Status.allStatusRank
            |> Map.toList
            |> List.filter (fun (name, _) -> prereq.Contains(name))
            |> List.map snd
        not (List.isEmpty needed) && Character.statusRank c >= List.min needed

    let private militaryEducation (c: Character) (prereq: string) : bool =
        let educated =
            match c.education with
            | Some "Military Academy" | Some "Teenage Draft" -> true
            | _ -> false
        educated || militaryCareer c prereq

    let private skillRank (c: Character) (prereq: string) : bool =
        let found =
            Tables.skillNames
            |> Set.toList
            |> List.filter (fun s -> prereq.Contains(s))
        if List.isEmpty found then false
        else
            let m = expertiseRegex.Match(prereq)
            let rank = if m.Success then int m.Groups.[1].Value else 1
            found |> List.exists (fun s -> (Character.skill s c).expertise >= rank)

    /// Cybertronic prerequisites name a Pillar and employee type ("AEM TIFF"),
    /// a Pillar alone ("SWI only") or a Division's career ("MCR TIFF only").
    /// Only Cybertronic characters have a Pillar, so for anyone else this rule
    /// decides nothing and the prerequisite is left to the permissive default.
    let private cybertronicColumn (c: Character) (prereq: string) : bool =
        if c.faction <> Some "Cybertronic" || c.cybertronic.pillar.IsNone then true
        else
            let m = cybertronicColumnRegex.Match(prereq)
            let groupValue (i: int) =
                let v = m.Groups.[i].Value
                if System.String.IsNullOrEmpty v then None else Some v
            let division = groupValue 1
            let pillar = m.Groups.[2].Value
            let employeeType = groupValue 3
            let state = c.cybertronic
            match division with
            | Some d ->
                let et =
                    match employeeType with
                    | Some e -> e
                    | None -> state.employeeType |> Option.defaultValue "None"
                List.contains $"{d} {et}" c.careers
            | None ->
                if state.pillar <> Some pillar then false
                else
                    match employeeType with
                    | None -> true
                    | Some e -> state.employeeType = Some e

    /// The Cartel book's "Persuasion" is the Persuade skill.
    let private persuadeRank (c: Character) (prereq: string) : bool =
        let m = expertiseRegex.Match(prereq)
        let rank = if m.Success then int m.Groups.[1].Value else 1
        (Character.skill "Persuade" c).expertise >= rank

    /// 'Clan Sterlings' (or 'Clan Axelthorpe or Smythe'): the Imperial clan
    /// recorded by Decision 3.
    let private clanMember (c: Character) (prereq: string) : bool =
        let m = clanRegex.Match(prereq)
        let names =
            m.Groups.[1].Value.Split([| " or " |], System.StringSplitOptions.None)
            |> Array.map (fun n -> n.Trim())
            |> Array.toList
        match Character.clan c with
        | Some clan -> List.contains clan names
        | None -> false

    /// 'Heretic of &lt;Apostle&gt;': the Dark Soul cult Iconic Careers. A Heretic
    /// keeps his birth faction, so this checks the affiliation and the cult
    /// recorded when he joined (the Patron Dark Apostle).
    let private hereticOf (c: Character) (prereq: string) : bool =
        let m = hereticOfRegex.Match(prereq)
        let apostle = m.Groups.[1].Value
        c.affiliation = Some "Heretic" && c.heretic.cult = Some apostle

    /// '&lt;field&gt; education': the school of Decision 5 teaches that field.
    let private educationField (c: Character) (prereq: string) : bool =
        let m = educationFieldRegex.Match(prereq)
        let field = m.Groups.[1].Value
        Tables.imperialEducationField c.education = Some field

    let private careerIs (career: string) (name: string) : bool =
        career.ToLowerInvariant().StartsWith(name.ToLowerInvariant())
        || career.ToLowerInvariant().Contains(name.ToLowerInvariant())

    /// '&lt;career&gt; career' and '&lt;career&gt; Primary Career' forms.
    ///
    /// A sub-career variant never enters the careers list (the rolled core
    /// career's name is recorded there), so the journal's 'Career variant: X'
    /// entries count as held careers too.
    let private namedCareer (c: Character) (prereq: string) : bool =
        let m = careerNameRegex.Match(prereq)
        let names =
            m.Groups.[1].Value.Split([| " or " |], System.StringSplitOptions.None)
            |> Array.map (fun n -> n.Trim())
            |> Array.toList
        let variantCareers =
            c.background
            |> List.filter (fun entry -> entry.StartsWith("Career variant: "))
            |> List.map (fun entry -> entry.Substring("Career variant: ".Length))
        let held = c.careers @ variantCareers
        held
        |> List.exists (fun career ->
            names |> List.exists (fun name -> careerIs career name))

    // ------------------------------------------------------------------
    // The rules registry, in matching order.
    //
    // Built by a function parameterised on the matcher so the "Any of" rule
    // can recurse into prereqMet for each of its parts (Python's _any_of calls
    // prereq_met). Only that one rule recurses; the rest are plain checks.
    // ------------------------------------------------------------------

    let private buildRules (recurse: Character -> string -> bool) : Rule list =
        [
            { matches = (fun p -> p.StartsWith("GM's Permission"))
              resolves = (fun _ _ -> true) }
            { matches = equals [ "Brotherhood only"; "Brotherhood" ]
              resolves = factionIs }
            { matches = equals factions
              resolves = factionIs }
            // the Dark Soul book: a Heretic is an affiliation, not a birth faction
            { matches = equals [ "Heretic" ]
              resolves = factionIs }
            { matches = matchesRegex hereticOfRegex
              resolves = hereticOf }
            { matches = equals [ "Mystic talent" ]
              resolves = isMystic }
            // Mishima faction prerequisites (caste / Mishima status ladder)
            { matches = equals [ "Any Samurai"; "Samurai" ]
              resolves = (fun c _ -> Character.caste c = Some "samurai") }
            { matches = equals [ "Any Commoner"; "Commoner" ]
              resolves = (fun c _ -> Character.caste c = Some "commoner") }
            { matches = matchesRegex samuraiTierRegex
              resolves = samuraiTier }
            { matches = equals [ "Student of a martial arts school" ]
              resolves = (fun c _ -> c.mishima.martialArtsSchool.IsSome) }
            { matches = equals [ "Not a student of a martial arts school" ]
              resolves = (fun c _ -> c.mishima.martialArtsSchool.IsNone) }
            { matches = equals [ "Military or Police Primary Career" ]
              resolves = militaryOrPoliceCareer }
            { matches = equals [ "Military Primary Career" ]
              resolves = militaryCareer }
            { matches = equals [ "10+ years in Military careers" ]
              resolves = (fun c _ -> c.capitol.militaryYears >= 10) }
            { matches = equals [ "Criminal Record" ]
              resolves = (fun c _ -> c.capitol.criminalRecord) }
            { matches = equals [ "From Mercury" ]
              resolves = fromMercury }
            { matches = matchesRegex fameRegex
              resolves = fame }
            { matches = equals [ "Military career" ]
              resolves = militaryCareer }
            { matches = equals [ "Rural career" ]
              resolves = ruralCareer }
            { matches = equals [ "Military or Rural career" ]
              resolves = militaryOrRuralCareer }
            { matches = equals [ "Pilgrim career" ]
              resolves = (fun c _ -> List.contains "Pilgrim" c.careers) }
            { matches = (fun p -> p.StartsWith("Any of "))
              resolves = (fun c p ->
                  let rest = p.Substring("Any of ".Length)
                  rest.Split(',')
                  |> Array.exists (fun part -> recurse c (part.Trim()))) }
            { matches = contains "Status"
              resolves = statusAtLeast }
            { matches = (fun p -> p.ToLowerInvariant().Contains("military education"))
              resolves = militaryEducation }
            // faction book forms: Imperial clan, school and career names
            { matches = matchesRegex clanRegex
              resolves = clanMember }
            { matches = matchesRegex educationFieldRegex
              resolves = educationField }
            { matches = matchesRegex careerNameRegex
              resolves = namedCareer }
            { matches = (fun p ->
                  Tables.skillNames |> Set.exists (fun s -> p.Contains(s)))
              resolves = skillRank }
            { matches = matchesRegex cybertronicColumnRegex
              resolves = cybertronicColumn }
            // the Cartel: Siege Perilous is a Cartel body, and it spells the
            // skill Persuade "Persuasion"
            { matches = equals [ "Member of Siege Perilous" ]
              resolves = (fun c _ -> c.affiliation = Some "Cartel") }
            { matches = contains "Persuasion"
              resolves = persuadeRank }
        ]

    /// Whether the character meets one written prerequisite. A prerequisite
    /// no rule matches is met (the permissive default).
    ///
    /// The matcher is recursive: the "Any of" rule re-enters it for each of its
    /// parts (Python's _any_of calls prereq_met). The rules list is rebuilt per
    /// call — a small, fixed list — so the recursion stays a plain recursive
    /// function (buildRules is passed the matcher) rather than a recursive
    /// object, which keeps initialization sound without a delayed reference.
    let rec prereqMet (c: Character) (prereq: string) : bool =
        let text = prereq.Trim()
        match buildRules prereqMet |> List.tryFind (fun rule -> rule.matches text) with
        | Some rule -> rule.resolves c text
        | None -> true
