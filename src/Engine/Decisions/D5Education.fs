namespace MC3.Engine.Decisions

open System
open System.Text.Json.Nodes
open MC3.Engine

/// <summary>
/// Decision 5: Education (the core Education Table, columns A/B/C).
///
/// Port of d5_education.py. The Python faction variants subclass D5Education
/// and override individual methods; F# has no inheritance, so the shared logic
/// lives in the module-level functions below and each variant file assembles
/// its own Decision value from them (function composition instead of
/// subclassing). The polymorphic `self.choices()` / `self._resolve()` calls
/// become explicit function parameters.
///
/// A result is a JsonObject carrying the keys the Python dict carried:
/// column, roll (int or null for a pick), name, data (the education stat
/// block), and — once the adolescent event is resolved — adolescent_roll,
/// adolescent_event, adolescent_traits, adolescent_effects, adolescent_mech,
/// persecution_roll (Mishima) and age_years (resolved out of the event mech).
/// The free method adds stage = "event" while the event pick is pending.
/// </summary>
module D5Education =

    /// The step title shared by every Decision 5 variant (the Python
    /// subclasses only override the prompt, never the title).
    let title = "Decision 5: Education"

    let prompt =
        "Roll 1d6 on Column A of the Education Table. One Life point picks " +
        "(or rolls) from Column A or B; two Life points pick (or roll) from " +
        "Column C. Afterwards, roll 2d20 on the Adolescent Event Table " +
        "(one Life point re-rolls)."

    let pendingPrompt = "Choose an adolescent event"

    // ------------------------------------------------------------------
    // Late-bound hooks: the Brotherhood apprentice and the Heretic overlay
    // ------------------------------------------------------------------
    // The Brotherhood apprenticeship (brotherhood.py) and the Dark Soul
    // Heretic rules (heretic.py) live in Brotherhood.fs and Heretic.fs, which
    // are compiled after the D5 files. As with EventMech.registerHereticPromote,
    // F# breaks the compile-order cycle with late-bound hooks: those modules
    // register their rules from a top-level 'do' binding, and until then the
    // defaults below are no-ops (a character who is not joining the
    // Brotherhood or a cult is unaffected).
    let mutable private apprenticeActionsHook : (DecisionContext -> ExtraActionItem list) option = None
    let mutable private apprenticeRunHook : (DecisionContext -> string -> JsonObject option) option = None
    let mutable private apprenticeApplyHook : (Character -> JsonObject -> Character) option = None
    let mutable private hereticExtraActionsHook : (Character -> string -> JsonObject option -> ExtraActionItem list) option = None
    let mutable private hereticRunExtraHook : (DecisionContext -> string -> JsonObject option) option = None
    let mutable private hereticChoiceSpecsHook : (Character -> JsonObject option -> ChoiceSpec list -> ChoiceSpec list) option = None
    let mutable private hereticApplyOverlayHook : (Character -> JsonObject -> Map<string, JsonNode> -> Character) option = None

    /// Registered by Brotherhood.fs: the extra action that turns the
    /// education result into a Brotherhood Apprenticeship (brotherhood.py:
    /// apprentice_actions / run_apprentice / apply_apprentice). `run` returns
    /// None for an action id that is not the apprentice joining.
    let registerBrotherhoodApprentice
        (actions: DecisionContext -> ExtraActionItem list)
        (run: DecisionContext -> string -> JsonObject option)
        (apply: Character -> JsonObject -> Character) : unit =
        apprenticeActionsHook <- Some actions
        apprenticeRunHook <- Some run
        apprenticeApplyHook <- Some apply

    /// Registered by Heretic.fs: the Dark Soul overlay of an education phase
    /// (heretic.py: extra_actions / run_extra / choice_specs / apply_overlay).
    let registerHereticOverlay
        (extraActions: Character -> string -> JsonObject option -> ExtraActionItem list)
        (runExtra: DecisionContext -> string -> JsonObject option)
        (choiceSpecs: Character -> JsonObject option -> ChoiceSpec list -> ChoiceSpec list)
        (applyOverlay: Character -> JsonObject -> Map<string, JsonNode> -> Character) : unit =
        hereticExtraActionsHook <- Some extraActions
        hereticRunExtraHook <- Some runExtra
        hereticChoiceSpecsHook <- Some choiceSpecs
        hereticApplyOverlayHook <- Some applyOverlay

    // Internal accessors with no-op defaults.
    let private apprenticeActions (ctx: DecisionContext) : ExtraActionItem list =
        match apprenticeActionsHook with Some f -> f ctx | None -> []

    let private apprenticeRun (ctx: DecisionContext) (extraId: string) : JsonObject option =
        match apprenticeRunHook with Some f -> f ctx extraId | None -> None

    let private apprenticeApply (c: Character) (result: JsonObject) : Character =
        match apprenticeApplyHook with Some f -> f c result | None -> c

    let private hereticExtraActions (c: Character) (phase: string) (result: JsonObject option) : ExtraActionItem list =
        match hereticExtraActionsHook with Some f -> f c phase result | None -> []

    let private hereticRunExtra (ctx: DecisionContext) (extraId: string) : JsonObject option =
        match hereticRunExtraHook with Some f -> f ctx extraId | None -> None

    let private hereticChoiceSpecs (c: Character) (result: JsonObject option) (specs: ChoiceSpec list) : ChoiceSpec list =
        match hereticChoiceSpecsHook with Some f -> f c result specs | None -> specs

    let private hereticApplyOverlay (c: Character) (result: JsonObject) (choices: Map<string, JsonNode>) : Character =
        match hereticApplyOverlayHook with Some f -> f c result choices | None -> c

    // ------------------------------------------------------------------
    // JSON helpers
    // ------------------------------------------------------------------

    /// The integer value of a result field, if present.
    let tryGetInt (key: string) (obj: JsonObject) : int option =
        match obj.[key] with
        | null -> None
        | :? JsonValue as v ->
            match v.TryGetValue<int>() with
            | true, i -> Some i
            | false, _ -> None
        | _ -> None

    /// The JsonObject value of a result field, if present.
    let tryGetObj (key: string) (obj: JsonObject) : JsonObject option =
        match obj.[key] with
        | :? JsonObject as o -> Some o
        | _ -> None

    /// Python truthiness of a JSON value (null/false/0/""/empty are falsy).
    let jsonTruthy (node: JsonNode) : bool =
        match node with
        | null -> false
        | :? JsonValue as v ->
            match v.TryGetValue<bool>() with
            | true, b -> b
            | false, _ ->
                match v.TryGetValue<int>() with
                | true, i -> i <> 0
                | false, _ ->
                    match v.TryGetValue<string>() with
                    | true, s -> s <> ""
                    | false, _ -> true
        | :? JsonArray as arr -> arr.Count > 0
        | :? JsonObject as o -> o.Count > 0
        | _ -> false

    /// Render a JSON value the way a Python f-string rendered the dict value:
    /// null becomes "None", strings as themselves.
    let pyStr (node: JsonNode) : string =
        match node with
        | null -> "None"
        | :? JsonValue as v ->
            match v.TryGetValue<string>() with
            | true, s -> s
            | false, _ -> v.ToString()
        | _ -> node.ToString()

    /// A deep copy of a stored result, so a re-roll or pending pick never
    /// mutates the recorded state in place.
    let cloneResult (result: JsonObject) : JsonObject =
        result.DeepClone() :?> JsonObject

    /// The education stat block of a result.
    let resultData (result: JsonObject) : JsonObject =
        match result.["data"] with
        | :? JsonObject as d -> d
        | _ -> decisionError "Education result has no data block"

    /// The JsonObject rows of a table array (non-object entries are skipped).
    let tableRows (arr: JsonArray) : JsonObject list =
        arr
        |> Seq.choose (fun item -> match item with :? JsonObject as o -> Some o | _ -> None)
        |> Seq.toList

    /// A JsonArray field of a JsonObject (raises if absent or not an array).
    let getArray (key: string) (obj: JsonObject) : JsonArray =
        match obj.[key] with
        | :? JsonArray as arr -> arr
        | _ -> decisionError $"Expected a JSON array field: {key}"

    /// A JsonObject field of a JsonObject (raises if absent or not an object).
    let getObject (key: string) (obj: JsonObject) : JsonObject =
        match obj.[key] with
        | :? JsonObject as o -> o
        | _ -> decisionError $"Expected a JSON object field: {key}"

    /// Build the base of a result: column, roll, name and the stat block
    /// (deep-cloned so the result never aliases a cached table row).
    let newResult (column: string option) (roll: int option) (name: string) (data: JsonObject) : JsonObject =
        let res = JsonObject()
        res.["column"] <- JsonBuild.optStrNode column
        res.["roll"] <- match roll with Some r -> JsonBuild.intNode r | None -> null
        res.["name"] <- JsonBuild.strNode name
        res.["data"] <- data.DeepClone()
        res

    /// Convert the recorded JSON choices into the ChoiceMap the Choices
    /// module validates. Single answers are JSON strings/numbers; multi
    /// answers are JSON arrays of strings.
    let choiceMapOf (choices: Map<string, JsonNode>) : ChoiceMap =
        choices
        |> Map.toList
        |> List.choose (fun (key, node) ->
            match node with
            | null -> None
            | :? JsonArray as arr ->
                let values =
                    arr
                    |> Seq.choose (fun item ->
                        match item with
                        | :? JsonValue as v ->
                            match v.TryGetValue<string>() with
                            | true, s -> Some s
                            | false, _ -> None
                        | _ -> None)
                    |> Seq.toList
                Some (key, ChoiceAnswer.Multi values)
            | :? JsonValue as v ->
                match v.TryGetValue<string>() with
                | true, s -> Some (key, ChoiceAnswer.Text s)
                | false, _ ->
                    match v.TryGetValue<int>() with
                    | true, i -> Some (key, ChoiceAnswer.Number i)
                    | false, _ -> None
            | _ -> None)
        |> Map.ofList

    // ------------------------------------------------------------------
    // The adolescent event (shared by the core table and most variants)
    // ------------------------------------------------------------------

    /// Roll 2d20 on the character's adolescent event table.
    let rollAdolescentCore (ctx: DecisionContext) : int * JsonObject =
        let roll = Dice.d20 ctx.rng + Dice.d20 ctx.rng
        roll, Tables.adolescentEventFor (Character.eventFaction ctx.character) roll

    /// The adolescent event table this character rolls on.
    let eventRowsCore (ctx: DecisionContext) : JsonArray =
        Tables.adolescentEventTable (Character.eventFaction ctx.character)

    /// Merge an adolescent event row into a result builder (transient): the
    /// event text, its resolved mech and the Mishima persecution die. The mech
    /// is resolved at roll time so replay stays deterministic.
    let private mergeEventRow (ctx: DecisionContext) (result: JsonObject) (roll: int) (row: JsonObject) : unit =
        result.["adolescent_roll"] <- JsonBuild.intNode roll
        result.["adolescent_event"] <- JsonBuild.strNode (Tables.getString "event" row)
        result.["adolescent_traits"] <- JsonBuild.strNode (Tables.getString "traits" row)
        result.["adolescent_effects"] <- JsonBuild.strNode (Tables.getString "effects" row)
        match tryGetObj "mech" row with
        | Some mech when mech.Count > 0 ->
            result.["adolescent_mech"] <- EventMech.resolveMechRandom ctx.rng mech result
        | _ -> ()
        if ctx.character.faction = Some "Mishima" then
            result.["persecution_roll"] <- JsonBuild.intNode (Dice.d20 ctx.rng)

    /// Attach the adolescent event to a resolved education. Parameterised by
    /// the table-rolling function so a variant (Cybertronic) can substitute
    /// its own table. The free method defers the event to a pending pick.
    let withEventsWith (rollAdolescent: DecisionContext -> int * JsonObject)
                       (ctx: DecisionContext) (resolved: JsonObject) : JsonObject =
        if ctx.character.free then
            resolved.["stage"] <- JsonBuild.strNode "event"
            resolved
        else
            let adoRoll, ado = rollAdolescent ctx
            mergeEventRow ctx resolved adoRoll ado
            resolved

    /// The core-table version of withEventsWith.
    let withEventsCore (ctx: DecisionContext) (resolved: JsonObject) : JsonObject =
        withEventsWith rollAdolescentCore ctx resolved

    // ------------------------------------------------------------------
    // Core column resolution (d5_education.py: _resolve)
    // ------------------------------------------------------------------

    /// Resolve a roll on a core column to a result. A meta row ("pick another
    /// one", no mandatory skills) resolves to a random real row of the column.
    let rec resolveCoreColumn (ctx: DecisionContext) (column: string) (roll: int) : JsonObject =
        let namesRow =
            Tables.educationNames ()
            |> Seq.tryPick (fun item ->
                match item with
                | :? JsonObject as row when Tables.getInt "roll" row = roll -> Some row
                | _ -> None)
            |> Option.defaultWith (fun () -> decisionError $"No education name for roll {roll}")
        let name = Tables.getString column namesRow
        let data = Tables.educationFor column roll
        if isNull (data.["mandatory skills"]) then
            // a meta row: resolve to another, real row of the same column
            let others =
                Tables.education column
                |> Seq.choose (fun item ->
                    match item with
                    | :? JsonObject as row when not (isNull (row.["mandatory skills"])) ->
                        Some (Tables.getInt "roll" row)
                    | _ -> None)
                |> Seq.toList
            resolveCoreColumn ctx column (Dice.pick ctx.rng others)
        else
            newResult (Some column) (Some roll) name data

    // ------------------------------------------------------------------
    // Rolling, picking and options (core table)
    // ------------------------------------------------------------------

    let coreRoll (ctx: DecisionContext) : JsonObject =
        withEventsCore ctx (resolveCoreColumn ctx "A" (Dice.d6 ctx.rng))

    let coreRollTarget (ctx: DecisionContext) (target: string) : JsonObject =
        withEventsCore ctx (resolveCoreColumn ctx target (Dice.d6 ctx.rng))

    /// Pick a core-table result by "column|description". Parameterised by the
    /// column-resolution function so a variant (Bauhaus) can substitute its own
    /// resolve while reusing the pick mechanics.
    let pickWith (resolve: DecisionContext -> string -> int -> JsonObject)
                 (ctx: DecisionContext) (optionId: string) : JsonObject =
        let sep = optionId.IndexOf('|')
        let column = if sep < 0 then optionId else optionId.Substring(0, sep)
        let name = if sep < 0 then "" else optionId.Substring(sep + 1)
        let roll =
            Tables.education column
            |> Seq.tryPick (fun item ->
                match item with
                | :? JsonObject as row when Tables.getString "description" row = name ->
                    Some (Tables.getInt "roll" row)
                | _ -> None)
            |> Option.defaultWith (fun () -> decisionError $"Unknown education: {name}")
        withEventsCore ctx (resolve ctx column roll)

    let corePick (ctx: DecisionContext) (optionId: string) : JsonObject =
        pickWith resolveCoreColumn ctx optionId

    /// The core table's options: roll on column B or C, or pick a result from
    /// any column. Meta rows are not offered to the free method (they would
    /// resolve to a random row, and the free method never rolls).
    let coreOptions (ctx: DecisionContext) : OptionItem list =
        let rollOptions = [
            { id = "B"; label = "Roll on Column B"; lp = 1; action = "roll"; note = None }
            { id = "C"; label = "Roll on Column C"; lp = 2; action = "roll"; note = None } ]
        let pickOptions =
            [ "A", 1; "B", 1; "C", 2 ]
            |> List.collect (fun (column, cost) ->
                Tables.education column
                |> Seq.choose (fun item -> match item with :? JsonObject as row -> Some row | _ -> None)
                |> Seq.filter (fun row ->
                    not ctx.character.free || not (isNull (row.["mandatory skills"])))
                |> Seq.map (fun row ->
                    let description = Tables.getString "description" row
                    { id = $"{column}|{description}"
                      label = $"{description} (Column {column})"
                      lp = cost
                      action = "pick"
                      note = None })
                |> Seq.toList)
        rollOptions @ pickOptions

    // ------------------------------------------------------------------
    // Re-rolling the adolescent event
    // ------------------------------------------------------------------

    let coreRerolls (ctx: DecisionContext) : RerollItem list =
        match ctx.state.result with
        | None -> []
        | Some _ ->
            if ctx.character.free then
                [ { id = "adolescent"; label = "Choose a different adolescent event"; lp = 0 } ]
            else
                [ { id = "adolescent"; label = "Re-roll adolescent event"; lp = 1 } ]

    /// Re-roll the adolescent event. Parameterised by the table-rolling
    /// function. Mirrors the Python original, which does not clear the previous
    /// event's mech or age years before merging the new event.
    let rerollWith (rollAdolescent: DecisionContext -> int * JsonObject)
                   (ctx: DecisionContext) (rerollId: string) : JsonObject =
        if rerollId <> "adolescent" || ctx.state.result.IsNone then
            decisionError "Nothing to re-roll"
        let result = ctx.state.result.Value
        if ctx.character.free then
            // re-open the event pick instead of rolling a new event
            let clone = cloneResult result
            clone.["stage"] <- JsonBuild.strNode "event"
            clone
        else
            let clone = cloneResult result
            let adoRoll, ado = rollAdolescent ctx
            mergeEventRow ctx clone adoRoll ado
            clone

    let coreReroll (ctx: DecisionContext) (rerollId: string) : JsonObject =
        rerollWith rollAdolescentCore ctx rerollId

    // ------------------------------------------------------------------
    // The free method: the adolescent event is picked from its table
    // ------------------------------------------------------------------

    /// Whether a result exists but still awaits the event pick (free method).
    let pendingPickCore (ctx: DecisionContext) : bool =
        ctx.character.free
        && match ctx.state.result with
           | Some result -> Tables.getString "stage" result = "event"
           | None -> false

    /// The pending pick's options: the event table rows as pick options.
    /// Parameterised by the event-rows function so a variant can substitute
    /// its own table.
    let pendingOptionsWith (eventRows: DecisionContext -> JsonArray)
                           (ctx: DecisionContext) : OptionItem list =
        Decision.eventTableOptions (eventRows ctx) "event"

    let pendingOptionsCore (ctx: DecisionContext) : OptionItem list =
        pendingOptionsWith eventRowsCore ctx

    /// Resolve the pending event pick into the result, closing the stage.
    /// Parameterised by the event-rows function.
    let pickPendingWith (eventRows: DecisionContext -> JsonArray)
                        (ctx: DecisionContext) (optionId: string) : JsonObject =
        let sep = optionId.IndexOf('|')
        let kind = if sep < 0 then optionId else optionId.Substring(0, sep)
        let raw = if sep < 0 then "" else optionId.Substring(sep + 1)
        let isDigits = not (String.IsNullOrEmpty raw) && raw |> Seq.forall Char.IsDigit
        if kind <> "event" || not isDigits then
            decisionError $"Unknown adolescent event: {optionId}"
        let roll = int raw
        match Tables.findRow (eventRows ctx) roll with
        | None -> decisionError $"No adolescent event for roll {roll}"
        | Some row ->
            let result =
                ctx.state.result
                |> Option.defaultWith (fun () -> decisionError "Roll or pick a result first.")
            let clone = cloneResult result
            for key in [ "adolescent_roll"; "adolescent_event"; "adolescent_traits"
                         "adolescent_effects"; "adolescent_mech"; "persecution_roll" ] do
                clone.Remove(key) |> ignore
            mergeEventRow ctx clone roll row
            clone.Remove("stage") |> ignore
            clone

    let pickPendingCore (ctx: DecisionContext) (optionId: string) : JsonObject =
        pickPendingWith eventRowsCore ctx optionId

    // ------------------------------------------------------------------
    // Extra actions (Brotherhood apprentice + Heretic overlay hooks)
    // ------------------------------------------------------------------

    let coreExtraActions (ctx: DecisionContext) : ExtraActionItem list =
        apprenticeActions ctx @ hereticExtraActions ctx.character "education" ctx.state.result

    let coreRunExtra (ctx: DecisionContext) (extraId: string) : JsonObject option =
        match apprenticeRun ctx extraId with
        | Some result -> Some result
        | None ->
            match hereticRunExtra ctx extraId with
            | Some result -> Some result
            | None -> decisionError $"Unknown action: {extraId}"

    // ------------------------------------------------------------------
    // Choices
    // ------------------------------------------------------------------

    /// The talent text of an education stat block.
    let talentText (data: JsonObject) : string =
        Talents.asText data.["talents"]

    /// Every skill whose talents the education may offer: the mandatory skills
    /// plus any skill named in the talent text.
    let eligibleTalentSkills (c: Character) (data: JsonObject) : string list =
        let text = talentText data
        let mandatory = Tables.getStringList "mandatory skills" data
        let fromText =
            Tables.skillNames
            |> Set.toList
            |> List.sort
            |> List.filter (fun skill -> text.Contains(skill))
        mandatory @ fromText

    /// The top talent of every talent tree (the mutant-talent options).
    let private mutantTalentTops () : string list =
        Tables.talents ()
        |> Seq.choose (fun item -> match item with :? JsonObject as tree -> Some tree | _ -> None)
        |> Seq.choose (fun tree ->
            match tree.["talents"] with
            | :? JsonArray as arr when arr.Count > 0 ->
                match arr.[arr.Count - 1] with
                | :? JsonObject as talent -> Some (Tables.getString "name" talent)
                | _ -> None
            | _ -> None)
        |> Seq.toList
        |> List.distinct

    /// The core choice specs for a resolved education: two elective skills,
    /// then (unless the Mystic talent is automatic) one eligible talent, then
    /// a mutant talent when the event mech grants one. The Heretic overlay
    /// adjusts the specs last (heretic.py: choice_specs).
    ///
    /// Parameterised by the eligible-skills function so a variant (Imperial)
    /// can widen the talent pool, as the Python _eligible_talent_skills
    /// override did.
    let coreChoiceSpecsWith (eligibleSkillsFn: Character -> JsonObject -> string list)
                            (c: Character) (result: JsonObject option) : ChoiceSpec list =
        match result with
        | None -> []
        | Some res ->
            let data = resultData res
            let electiveSpec = {
                Choices.defaultSpec with
                    name = "elective_skills"
                    label = "Elective skills: choose two"
                    kind = ChoiceKind.Multi
                    count = Some 2
                    options = Tables.getStringList "elective skills" data }
            if (talentText data).Contains("Mystic") then
                // Brotherhood Apprenticeship: the Mystic talent is automatic
                hereticChoiceSpecs c result [ electiveSpec ]
            else
                let eligible = Choices.talentsFor c (eligibleSkillsFn c data)
                let specs =
                    if List.isEmpty eligible then [ electiveSpec ]
                    else
                        [ electiveSpec
                          { Choices.defaultSpec with
                              name = "talent"
                              label = "Select one talent"
                              kind = ChoiceKind.Select
                              count = Some 1
                              options = eligible } ]
                let specs =
                    match tryGetObj "adolescent_mech" res with
                    | Some mech when jsonTruthy (mech.["mutant_talent"]) ->
                        specs @ [
                            { Choices.defaultSpec with
                                name = "mutant_talent"
                                label = "Mutant talent (top of a talent tree)"
                                kind = ChoiceKind.Select
                                count = Some 1
                                options = mutantTalentTops () } ]
                    | _ -> specs
                hereticChoiceSpecs c result specs

    /// The core choice specs with the core eligible-skills rule.
    let coreChoiceSpecs (c: Character) (result: JsonObject option) : ChoiceSpec list =
        coreChoiceSpecsWith eligibleTalentSkills c result

    // ------------------------------------------------------------------
    // Applying
    // ------------------------------------------------------------------

    let private train1 (c: Character) (skill: string) : Character =
        let _, c' = Character.trainSkill skill 1 "E" c
        c'

    /// Raise the attribute bonuses of an education stat block.
    let private applyAttribs (c: Character) (block: JsonObject) : Character =
        match block.["attribs"] with
        | :? JsonObject as attribs ->
            (c, attribs)
            ||> Seq.fold (fun c kvp ->
                let bonus =
                    match kvp.Value with
                    | :? JsonValue as v ->
                        match v.TryGetValue<int>() with
                        | true, i -> i
                        | false, _ -> 0
                    | _ -> 0
                if bonus <> 0 then Character.raiseAttribute kvp.Key bonus c else c)
        | _ -> c

    /// Record the free career(s) of an education stat block. The field is a
    /// single name or a list of names; each name becomes one entry (the career
    /// step expands them, as the Python free_career_names did).
    let private applyFreeCareer (c: Character) (block: JsonObject) : Character =
        let add (c: Character) (name: string) =
            if String.IsNullOrEmpty name then c
            else { c with freeCareers = c.freeCareers @ [ name ] }
        let addNode (c: Character) (node: JsonNode) =
            match node with
            | :? JsonValue as v ->
                match v.TryGetValue<string>() with
                | true, s -> add c s
                | false, _ -> c
            | _ -> c
        match block.["Free career"] with
        | null -> c
        | :? JsonArray as arr -> (c, arr) ||> Seq.fold addNode
        | node -> addNode c node

    /// The faction event mech of the adolescent event (Mishima persecution,
    /// Capitol fame/records, ...), the age it adds, and a mutant talent.
    let applyAdolescentSideEffects (c: Character) (result: JsonObject)
                                   (choices: ChoiceMap) (specs: Map<string, ChoiceSpec>) : Character =
        let c = EventMech.applyPersecution c result "persecution_roll"
        let mech = tryGetObj "adolescent_mech" result |> Option.defaultValue (JsonObject())
        let c = EventMech.applyEventMech c mech
        let c =
            match tryGetInt "age_years" result with
            | Some years when years <> 0 ->
                Character.log $"Event adds {years} years to your age" { c with age = c.age + years }
            | _ -> c
        if jsonTruthy (mech.["mutant_talent"]) then
            match Map.tryFind "mutant_talent" specs with
            | Some spec ->
                match Choices.choiceValue choices "mutant_talent" (Some spec) with
                | ChoiceAnswer.Text name -> Talents.gain c name
                | _ -> c
            | None -> c
        else c

    /// Apply a recorded education result and the player's choices. Pure.
    ///
    /// `specsFn` is the decision's own choices function: the Python original
    /// calls self.choices(character) polymorphically, so a variant's apply
    /// validates against the variant's specs (Capitol's streetwise sub-pick,
    /// Whitestar's widened electives, Imperial's school pick, ...).
    ///
    /// `specsResult` is the result the specs are computed from. The Python
    /// original reads self.result for the specs but data["result"] for the
    /// stat block, and a variant's apply may adjust data["result"] (Capitol's
    /// Streetwise sub-pick, Imperial's Choose One, Cybertronic's ignored
    /// Career) without touching self.result. Keeping the two apart reproduces
    /// that: the specs validate against the result the player saw, the block
    /// applies the adjusted result. For a variant that does not adjust the
    /// result, pass input.result as specsResult.
    let applyCore (specsFn: Character -> JsonObject option -> ChoiceSpec list)
                  (specsResult: JsonObject option)
                  (stepTitle: string) (c: Character) (input: DecisionInput) : Character =
        let c = Character.spendLp input.lpSpent stepTitle c
        let result =
            input.result
            |> Option.defaultWith (fun () -> decisionError "Roll or pick a result first.")
        let block = resultData result
        // the specs are computed before any training, as the Python original did
        let specs = specsFn c specsResult |> List.map (fun s -> s.name, s) |> Map.ofList
        let choices = choiceMapOf input.choices

        let c = applyAttribs c block
        let c = (c, Tables.getStringList "mandatory skills" block) ||> List.fold train1
        let electiveSpec =
            Map.tryFind "elective_skills" specs
            |> Option.defaultWith (fun () -> decisionError "Missing elective_skills spec")
        let electives = Choices.multiValues choices electiveSpec true
        let c = (c, electives) ||> List.fold train1

        let c =
            if (talentText block).Contains("Mystic") then
                Talents.gain c "Mystic"
            else
                match Map.tryFind "talent" specs with
                | Some spec when not (List.isEmpty spec.options) ->
                    match Choices.choiceValue choices "talent" (Some spec) with
                    | ChoiceAnswer.Text name -> Talents.gain c name
                    | _ -> c
                | _ -> c

        let name = Tables.getString "name" result
        let c = { c with education = Some name }
        let c = applyFreeCareer c block
        let c = (c, Tables.getStringList "equipment" block) ||> List.fold (fun c item -> Character.addEquipment item c)
        // NB: string literals may not appear inside an interpolated-string
        // hole (FS3373), so the result fields are read into bindings first.
        let column = pyStr result.["column"]
        let adoRoll = Tables.getInt "adolescent_roll" result
        let adoEvent = Tables.getString "adolescent_event" result
        let adoTraits = Tables.getString "adolescent_traits" result
        let adoEffects = Tables.getString "adolescent_effects" result
        let c = Character.log $"Education: {name} (Column {column})" c
        let c =
            Character.log
                $"Adolescent event ({adoRoll}): {adoEvent}. Traits: {adoTraits}. Effects: {adoEffects}"
                c
        let c = applyAdolescentSideEffects c result choices specs
        let c = apprenticeApply c result
        hereticApplyOverlay c result input.choices

    // ------------------------------------------------------------------
    // The core Decision value
    // ------------------------------------------------------------------

    /// Decision 5 on the core Education Table.
    let decision : Decision =
        { Decision.baseDecision "d5" title prompt with
            pendingPrompt = pendingPrompt
            canRoll = true
            options = Some coreOptions
            rerolls = Some coreRerolls
            extraActions = Some coreExtraActions
            choices = Some (fun ctx -> coreChoiceSpecs ctx.character ctx.state.result)
            pendingPick = Some pendingPickCore
            pendingOptions = Some pendingOptionsCore
            roll = Some coreRoll
            rollTarget = Some coreRollTarget
            pick = Some corePick
            pickPending = Some pickPendingCore
            reroll = Some coreReroll
            runExtra = Some coreRunExtra
            apply = fun c input -> applyCore coreChoiceSpecs input.result title c input }
