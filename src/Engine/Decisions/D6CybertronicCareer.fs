namespace MC3.Engine.Decisions

open System.Text.Json.Nodes
open MC3.Engine

// FS0040: `decision` builds a recursive record so `pick` dispatches through
// `self` (the Python virtual methods). `self` is only read inside the deferred
// closure, which runs after construction, so the delayed-reference
// initialization check never triggers.
#nowarn "40"

/// <summary>
/// D6CybertronicCareer. (Port of d6_cybertronic_career.py.)
///
/// Cybertronic variant (faction source book): the Primary Career Table is
/// organised by Pillar and Division, so 1d6 is rolled on the column of the
/// character's own Pillar and the employee type then picks which of the two
/// careers of the division rolled he enters (VAC or TIFF). One Life point
/// chooses any career of the Pillar; the Intelligence Gathering and Collating
/// division is never on the table (the book keeps it off player characters).
///
/// Only roll, rollTarget, pick and options are overridden; choices, apply,
/// rerolls and the free-method pending pick are inherited from D6Career.
/// </summary>
module D6CybertronicCareer =

    /// The character's Cybertronic state, validated (Python _state).
    let private state (character: Character) : CybertronicState =
        let s = character.cybertronic
        let validEmployee = s.employeeType = Some "VAC" || s.employeeType = Some "TIFF"
        if s.pillar.IsNone || not validEmployee then
            decisionError "Your Pillar and employee type are not established: resolve Decision 3 first"
        s

    let private pillar (character: Character) : string =
        (state character).pillar.Value

    /// The Pillar's career rows (Python _rows).
    let private rows (character: Character) : JsonArray =
        let variants = Tables.careerVariantsCybertronic ()
        let pil = pillar character
        match variants.[pil] with
        | :? JsonArray as arr -> arr
        | _ -> decisionError $"No career column for Pillar {pil}"

    /// The employee type's block of a division row (Python _resolved).
    let private resolved (pillar: string) (row: JsonObject) (employeeType: string) : JsonObject =
        let block =
            match row.[employeeType] with
            | :? JsonObject as b -> b
            | _ -> decisionError $"No {employeeType} block for this career row"
        let result = JsonObject()
        result.["column"] <- JsonBuild.strNode pillar
        result.["roll"] <-
            row.["roll"] |> Option.ofObj |> Option.map (fun n -> n.DeepClone()) |> Option.toObj
        result.["career"] <- JsonBuild.strNode (Tables.getString "career" block)
        result.["data"] <- block.DeepClone()
        result.["division"] <- JsonBuild.strNode (Tables.getString "division" row)
        result.["employee_type"] <- JsonBuild.strNode employeeType
        result

    let private rollImpl (phase: int) (ctx: DecisionContext) : JsonObject =
        let character = ctx.character
        let s = state character
        let roll = Dice.d6 ctx.rng
        match Tables.findRow (rows character) roll with
        | None -> decisionError $"No career for roll {roll} on the {s.pillar.Value} column"
        | Some row ->
            let res = resolved s.pillar.Value row s.employeeType.Value
            CareerRolling.withEvents ctx.rng res character

    let private rollTargetImpl (phase: int) (ctx: DecisionContext) (target: string) : JsonObject =
        rollImpl phase ctx

    let private pickImpl (self: Decision) (phase: int) (ctx: DecisionContext) (optionId: string) : JsonObject =
        let character = ctx.character
        let s = state character
        let valid =
            Decision.getOptions self ctx |> List.map (fun o -> o.id) |> Set.ofList
        if not (Set.contains optionId valid) then
            decisionError $"Unknown career on your Pillar's table: {optionId}"
        let row =
            rows character
            |> Seq.tryPick (fun item ->
                match item with
                | :? JsonObject as r ->
                    match r.[s.employeeType.Value] with
                    | :? JsonObject as block when Tables.getString "career" block = optionId -> Some r
                    | _ -> None
                | _ -> None)
            |> Option.defaultWith (fun () ->
                decisionError $"Unknown career on your Pillar's table: {optionId}")
        let res = resolved s.pillar.Value row s.employeeType.Value
        res.["picked"] <- JsonBuild.boolNode true
        CareerRolling.withEvents ctx.rng res character

    let private optionsImpl (phase: int) (ctx: DecisionContext) : OptionItem list =
        let character = ctx.character
        let s = state character
        rows character
        |> Seq.choose (fun item ->
            match item with
            | :? JsonObject as row ->
                match row.[s.employeeType.Value] with
                | :? JsonObject as block ->
                    let career = Tables.getString "career" block
                    let division = Tables.getString "division" row
                    let pil = s.pillar.Value
                    Some { id = career
                           label = $"{career} ({division}, {pil})"
                           lp = 1
                           action = "pick"
                           note = None }
                | _ -> None
            | _ -> None)
        |> Seq.toList

    let decision (phase: int) : Decision =
        let baseD = D6Career.decision phase
        let rec self = {
            baseD with
                options = Some (optionsImpl phase)
                roll = Some (rollImpl phase)
                rollTarget = Some (rollTargetImpl phase)
                pick = Some (fun ctx optionId -> pickImpl self phase ctx optionId)
        }
        self
