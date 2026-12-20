namespace MC3.Engine

/// <summary>
/// Social status ladders. Each faction source book replaces the core social
/// status table with its own, and ranks are only ever compared inside one
/// faction's ladder (a Mishiman "Samurai Lord" and a Capitol "Capitalist
/// Class" both rank 3+ but mean different things).
/// </summary>
module Status =

    let private coreRank : Map<string, int> =
        Map.ofList [
            "Unemployed Underclass", 0
            "Employed Underclass", 1
            "Working Lower", 2
            "Working Middle", 3
            "Upper", 4
            "Elite", 5
        ]

    let private mishimaRank : Map<string, int> =
        Map.ofList [
            "Commoner: Faceless", 0
            "Commoner: Worker", 1
            "Commoner: Guildsman", 2
            "Samurai: Ronin/Life", 0
            "Samurai (Low Shareholder)", 1
            "Samurai (High Shareholder)", 2
            "Samurai Lord", 3
        ]

    let private mishimaLadders : Map<string, string list> =
        Map.ofList [
            "commoner", ["Commoner: Faceless"; "Commoner: Worker"; "Commoner: Guildsman"]
            "samurai", ["Samurai: Ronin/Life"; "Samurai (Low Shareholder)";
                        "Samurai (High Shareholder)"; "Samurai Lord"]
        ]

    let private capitolRank : Map<string, int> =
        Map.ofList [
            "Underclass", 0
            "Working Poor", 1
            "Working Class", 2
            "Lower Middle Class", 3
            "Upper Middle Class", 4
            "Capitalist Class", 5
        ]

    let private bauhausRank : Map<string, int> =
        Map.ofList [
            "Thrall", 0
            "Commoner", 1
            "Retainer", 2
            "Nobility", 3
            "Noble: Great House", 4
            "Noble: Electoral House", 5
        ]

    let private bauhausLadder : string list =
        ["Thrall"; "Commoner"; "Retainer"; "Nobility";
         "Noble: Great House"; "Noble: Electoral House"]

    let private nobleStatuses : Set<string> =
        Set.ofList ["Nobility"; "Noble: Great House"; "Noble: Electoral House"]

    let private cybertronicRank : Map<string, int> =
        Map.ofList [
            "VAC, AEM", 0; "VAC, RDM", 0; "VAC, SWI", 0
            "TIFF, AEM", 1; "TIFF, RDM", 1; "TIFF, SWI", 1
        ]

    let private whitestarRank : Map<string, int> =
        Map.ofList [
            "Those Who Gather", 0
            "Those Who Renew", 1
            "Those Who Preserve", 2
            "Those Who Organise", 3
            "Those Who Govern", 4
            "Those Who Counsel", 5
        ]

    let private imperialRank : Map<string, int> =
        [0..6] |> List.map (fun r -> $"Social Standing {r}", r) |> Map.ofList

    let imperialLadder : string list =
        [0..6] |> List.map (fun r -> $"Social Standing {r}")

    let private factionRanks : Map<string, Map<string, int>> =
        Map.ofList [
            "Mishima", mishimaRank
            "Capitol", capitolRank
            "Bauhaus", bauhausRank
            "Cybertronic", cybertronicRank
            "Imperial", imperialRank
            "Whitestar", whitestarRank
        ]

    /// Every status name of every faction, for "Status" prerequisites.
    let allStatusRank : Map<string, int> =
        [coreRank; mishimaRank; capitolRank; bauhausRank;
         cybertronicRank; imperialRank; whitestarRank]
        |> List.collect (Map.toList)
        |> Map.ofList

    /// Rank of a status inside its faction's ladder (-1 if unknown).
    let rankOf (faction: string option) (status: string option) : int =
        let table =
            match faction with
            | Some f -> Map.tryFind f factionRanks |> Option.defaultValue coreRank
            | None -> coreRank
        match status with
        | Some s when Map.containsKey s table -> table.[s]
        | Some s -> Map.tryFind s coreRank |> Option.defaultValue -1
        | None -> -1

    /// Bauhaus nobility: Nobility or a Noble House status.
    let isNoble (status: string option) : bool =
        match status with
        | Some s -> Set.contains s nobleStatuses
        | None -> false

    /// Mishima caste, derived from the social status name.
    let casteOf (status: string option) : string option =
        match status with
        | Some s when s.StartsWith("Samurai") -> Some "samurai"
        | Some s when s.StartsWith("Commoner") -> Some "commoner"
        | _ -> None

    let mishimaLadderFor (status: string option) : string list =
        match casteOf status with
        | Some caste -> Map.tryFind caste mishimaLadders |> Option.defaultValue []
        | None -> []

    /// Move a status up/down its ladder, clamped at both ends.
    let shifted (status: string option) (ladder: string list) (steps: int) : string option =
        match status with
        | Some s when List.contains s ladder ->
            let index = List.findIndex ((=) s) ladder
            let newIndex = max 0 (min (ladder.Length - 1) (index + steps))
            Some ladder.[newIndex]
        | _ -> None

    /// One category down the Bauhaus ladder, minimum Thrall.
    let demoted (status: string option) : string option =
        match status with
        | Some s when List.contains s bauhausLadder ->
            let index = List.findIndex ((=) s) bauhausLadder
            Some bauhausLadder.[max 0 (index - 1)]
        | _ -> None
