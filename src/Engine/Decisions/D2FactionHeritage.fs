namespace MC3.Engine.Decisions

open System
open System.Text.Json.Nodes
open MC3.Engine

/// <summary>
/// Decision 2: Birth faction and heritage (d2_faction_heritage.py).
///
/// Roll 1d6 on the Faction Table: on 1-3 a Freelancer, Criminal or Microcorp
/// employee who also rolls on the Heritage Table for the parents' corporation;
/// on 4-6 born into one of the major corporations. One Life point picks both
/// results. In the free method the faction event is picked from its table as a
/// pending pick instead of rolled.
///
/// The result is a JsonObject built by roll/pick/reroll/pickPending and stored
/// by the controller in DecisionState.result; apply reads it back from
/// DecisionInput.result. Choice specs are built by <see cref="specsFor"/> from
/// the result, so the same function serves the choices capability (which reads
/// the pending result) and apply (which reads the recorded result).
/// </summary>
module D2FactionHeritage =

    let private title = "Decision 2: Birth Faction"

    let private prompt =
        "Roll 1d6 on the Faction Table: on 1-3 you are a Freelancer, Criminal " +
        "or Microcorp employee and roll on the Heritage Table for your parents' " +
        "corporation; on 4-6 you are born into one of the major corporations. " +
        "One Life point picks both results."

    // ------------------------------------------------------------------
    // Reading the recorded input (shared shape for the decision modules)
    // ------------------------------------------------------------------

    /// A JSON choice answer as a ChoiceAnswer: a string is Text, a number is
    /// Number, an array of strings is Multi (the Python dict held plain values).
    let private answerOfNode (node: JsonNode) : ChoiceAnswer =
        match node with
        | null -> ChoiceAnswer.Text ""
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
            |> ChoiceAnswer.Multi
        | :? JsonValue as v ->
            match v.TryGetValue<string>() with
            | true, s -> ChoiceAnswer.Text s
            | false, _ ->
                match v.TryGetValue<int>() with
                | true, i -> ChoiceAnswer.Number i
                | false, _ -> ChoiceAnswer.Text (v.ToString())
        | _ -> ChoiceAnswer.Text (node.ToString())

    let private toChoiceMap (choices: Map<string, JsonNode>) : ChoiceMap =
        choices |> Map.map (fun _ node -> answerOfNode node)

    /// The single string answer to a select spec, validated against its options.
    let private readChoice (map: ChoiceMap) (name: string) (spec: ChoiceSpec option) : string =
        match Choices.choiceValue map name spec with
        | ChoiceAnswer.Text s -> s
        | ChoiceAnswer.Number n -> string n
        | ChoiceAnswer.Multi _ -> decisionError $"Invalid choice for {name}"

    /// Render a JSON value the way the Python f-strings did in the log lines:
    /// null becomes "None", booleans "True"/"False", lists "[1, 2]".
    let private renderNode (node: JsonNode) : string =
        let renderValue (v: JsonValue) : string =
            match v.TryGetValue<string>() with
            | true, s -> s
            | false, _ ->
                match v.TryGetValue<int>() with
                | true, i -> string i
                | false, _ ->
                    match v.TryGetValue<bool>() with
                    | true, b -> if b then "True" else "False"
                    | false, _ -> v.ToString()
        match node with
        | null -> "None"
        | :? JsonValue as v -> renderValue v
        | :? JsonArray as arr ->
            arr
            |> Seq.map (fun item ->
                match item with
                | :? JsonValue as v -> renderValue v
                | null -> "None"
                | other -> other.ToString())
            |> String.concat ", "
            |> fun inner -> $"[{inner}]"
        | _ -> node.ToString()

    /// A deep copy of a result JsonObject (DeepClone returns JsonNode).
    let private cloneObj (obj: JsonObject) : JsonObject =
        obj.DeepClone() :?> JsonObject

    /// Split on the first '|', like Python's str.partition.
    let private partition (separator: char) (text: string) : string * string =
        let index = text.IndexOf(separator)
        if index < 0 then text, ""
        else text.Substring(0, index), text.Substring(index + 1)

    // ------------------------------------------------------------------
    // Result building
    // ------------------------------------------------------------------

    /// Roll the faction event for a heritage: the die and the event text.
    let private rollEvent (rng: Random) (heritage: string) : int * string =
        let roll = Dice.d6 rng
        roll, Tables.factionEventFor heritage roll

    /// The result of a roll or pick. In the free method the faction event is
    /// picked from its table as a pending pick (stage = "event"), not rolled.
    let private makeResult (c: Character) (rng: Random)
                           (faction: string) (heritage: string) (picked: bool) : JsonObject =
        let obj = JsonObject()
        obj.["faction"] <- JsonBuild.strNode faction
        obj.["heritage"] <- JsonBuild.strNode heritage
        obj.["picked"] <- JsonBuild.boolNode picked
        if c.free then
            obj.["stage"] <- JsonBuild.strNode "event"
        else
            let eventRoll, eventText = rollEvent rng heritage
            obj.["event_roll"] <- JsonBuild.intNode eventRoll
            obj.["event_text"] <- JsonBuild.strNode eventText
        obj

    let private factionRowAt (index: int) : JsonObject =
        match Tables.factions().[index] with
        | :? JsonObject as row -> row
        | _ -> decisionError "Invalid faction table row"

    // ------------------------------------------------------------------
    // Choice specs (shared by the choices capability and apply)
    // ------------------------------------------------------------------

    /// The faction's fixed skills (every skill but the "Heritage" placeholder).
    let private fixedSkills (faction: JsonObject) : string list =
        Tables.getStringList "skills" faction
        |> List.filter (fun s -> s <> "Heritage")

    let private specsFor (result: JsonObject option) : ChoiceSpec list =
        match result with
        | None -> []
        | Some r ->
            let faction = Tables.factionByName (Tables.getString "faction" r)
            let heritage = Tables.factionByName (Tables.getString "heritage" r)
            let heritageName = Tables.getString "name" heritage
            let specs = ResizeArray<ChoiceSpec>()
            let signatureOptions =
                if Tables.getInt "id" faction <= 3 then
                    if Tables.getString "name" faction = "Freelancer" then
                        specs.Add(
                            { Choices.defaultSpec with
                                name = "freelancer_skill"
                                label = "Freelancer: select Thievery or Education"
                                kind = ChoiceKind.Select
                                count = Some 1
                                options = fixedSkills faction })
                    specs.Add(
                        { Choices.defaultSpec with
                            name = "heritage_skill"
                            label = $"Skill from {heritageName} heritage"
                            kind = ChoiceKind.Select
                            count = Some 1
                            options = Tables.getStringList "skills" heritage })
                    fixedSkills faction @ Tables.getStringList "skills" heritage
                else
                    fixedSkills faction
            specs.Add(
                { Choices.defaultSpec with
                    name = "signature_skill"
                    label = "Nominate your first Signature Skill (gains an additional rank)"
                    kind = ChoiceKind.Select
                    count = Some 1
                    options = signatureOptions })
            specs |> Seq.toList

    // ------------------------------------------------------------------
    // Applying
    // ------------------------------------------------------------------

    let private applyD2 (c: Character) (input: DecisionInput) : Character =
        let c = Character.spendLp input.lpSpent title c
        let result =
            input.result
            |> Option.defaultWith (fun () -> decisionError "Roll or pick a result first.")
        let faction = Tables.factionByName (Tables.getString "faction" result)
        let heritage = Tables.factionByName (Tables.getString "heritage" result)
        let heritageName = Tables.getString "name" heritage
        let choiceMap = toChoiceMap input.choices
        let specs = specsFor (Some result) |> List.map (fun s -> s.name, s) |> Map.ofList

        let gained = ResizeArray<string>()
        if Tables.getInt "id" faction <= 3 then
            if Tables.getString "name" faction = "Freelancer" then
                gained.Add(readChoice choiceMap "freelancer_skill" (Map.tryFind "freelancer_skill" specs))
            else
                gained.AddRange(fixedSkills faction)
            gained.Add(readChoice choiceMap "heritage_skill" (Map.tryFind "heritage_skill" specs))
        else
            gained.AddRange(fixedSkills faction)

        let c =
            (c, gained |> Seq.toList)
            ||> List.fold (fun c skill ->
                let _, c' = Character.trainSkill skill 1 "E" c
                c')
        let signature = readChoice choiceMap "signature_skill" (Map.tryFind "signature_skill" specs)
        let c = Character.nominateSignature signature c

        let languages = Tables.getStringList "languages" faction @ [ "Luna Patois" ]
        let c =
            (c, languages)
            ||> List.fold (fun c lang ->
                if lang = "Heritage" then
                    (c, Tables.getStringList "languages" heritage)
                    ||> List.fold (fun c hl -> Character.addLanguage hl c)
                else
                    Character.addLanguage lang c)

        let c = Talents.gain c (Tables.getString "talent" faction)
        let c =
            { c with
                faction = Some (Tables.getString "name" faction)
                heritage = Some heritageName }
        let eventRollText = renderNode result.["event_roll"]
        let eventText = Tables.getString "event_text" result
        Character.log $"Faction event ({eventRollText}, {heritageName}): {eventText}" c

    // ------------------------------------------------------------------
    // The decision
    // ------------------------------------------------------------------

    let decision : Decision =
        { Decision.baseDecision "d2" title prompt with
            canRoll = true
            pendingPrompt = "Choose a faction event"
            options = Some (fun _ ->
                let corps = Tables.heritageFactions()
                let born =
                    corps
                    |> List.map (fun corp ->
                        let name = Tables.getString "name" corp
                        { id = $"{name}|{name}"
                          label = $"{name} (born into the corporation)"
                          lp = 1
                          action = "pick"
                          note = None })
                let hired =
                    Tables.factions()
                    |> Seq.choose (fun item ->
                        match item with :? JsonObject as row -> Some row | _ -> None)
                    |> Seq.filter (fun row -> Tables.getInt "id" row <= 3)
                    |> Seq.collect (fun f ->
                        let factionName = Tables.getString "name" f
                        corps
                        |> List.map (fun corp ->
                            let corpName = Tables.getString "name" corp
                            { id = $"{factionName}|{corpName}"
                              label = $"{factionName} with {corpName} heritage"
                              lp = 1
                              action = "pick"
                              note = None }))
                    |> Seq.toList
                born @ hired)
            roll = Some (fun ctx ->
                let roll = Dice.d6 ctx.rng
                let heritage =
                    Tables.heritageFactions()
                    |> List.item (Dice.d6 ctx.rng - 1)
                    |> Tables.getString "name"
                let faction =
                    if roll <= 3 then Tables.getString "name" (factionRowAt (roll - 1))
                    else heritage
                makeResult ctx.character ctx.rng faction heritage false)
            pick = Some (fun ctx optionId ->
                let parts = optionId.Split('|')
                let faction = parts.[0]
                let heritage = parts.[1]
                makeResult ctx.character ctx.rng faction heritage true)
            rerolls = Some (fun ctx ->
                match ctx.state.result with
                | None -> []
                | Some _ ->
                    if ctx.character.free then
                        [ { id = "event"; label = "Choose a different faction event"; lp = 0 } ]
                    else
                        [ { id = "event"; label = "Re-roll faction event"; lp = 1 } ])
            reroll = Some (fun ctx rerollId ->
                let result =
                    ctx.state.result
                    |> Option.defaultWith (fun () -> decisionError "Nothing to re-roll")
                if rerollId <> "event" then
                    decisionError "Nothing to re-roll"
                if ctx.character.free then
                    // re-open the event pick instead of rolling a new event
                    let r = cloneObj result
                    r.["stage"] <- JsonBuild.strNode "event"
                    r
                else
                    let heritage = Tables.getString "heritage" result
                    let roll, text = rollEvent ctx.rng heritage
                    let r = cloneObj result
                    r.["event_roll"] <- JsonBuild.intNode roll
                    r.["event_text"] <- JsonBuild.strNode text
                    r)
            pendingPick = Some (fun ctx ->
                ctx.character.free
                && (match ctx.state.result with
                    | Some r -> Tables.getString "stage" r = "event"
                    | None -> false))
            pendingOptions = Some (fun ctx ->
                match ctx.state.result with
                | None -> []
                | Some result ->
                    let heritage = Tables.getString "heritage" result
                    Tables.factionEvents()
                    |> Seq.choose (fun item ->
                        match item with
                        | :? JsonObject as row ->
                            let label = Tables.getString heritage row
                            if String.IsNullOrEmpty label then None
                            else
                                let roll = Tables.getInt "roll" row
                                Some { id = $"event|{roll}"
                                       label = label
                                       lp = 0
                                       action = "pick"
                                       note = None }
                        | _ -> None)
                    |> Seq.toList)
            pickPending = Some (fun ctx optionId ->
                let result =
                    ctx.state.result
                    |> Option.defaultWith (fun () -> decisionError "Roll or pick a result first.")
                let kind, raw = partition '|' optionId
                let isDigit = not (String.IsNullOrEmpty raw) && raw |> Seq.forall Char.IsDigit
                if kind <> "event" || not isDigit then
                    decisionError $"Unknown faction event: {optionId}"
                let roll = int raw
                let heritage = Tables.getString "heritage" result
                let r = cloneObj result
                r.["event_roll"] <- JsonBuild.intNode roll
                r.["event_text"] <- JsonBuild.strNode (Tables.factionEventFor heritage roll)
                r.Remove("stage") |> ignore
                r)
            choices = Some (fun ctx -> specsFor ctx.state.result)
            apply = applyD2 }
