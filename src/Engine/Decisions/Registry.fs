namespace MC3.Engine.Decisions

open System.Text.Json.Nodes
open MC3.Engine

/// <summary>
/// One applied step in the lifepath history: the step key plus the full
/// recorded input (roll result, player choices, Life points spent). Replaying
/// the records onto a fresh Character reproduces the state exactly, which is
/// what undo, rebuild and serialization rely on.
///
/// Defined here (rather than in Lifepath.fs) because Registry.nextKey reads
/// the record and Registry compiles before the Lifepath controller.
/// </summary>
type HistoryRecord = {
    key: string
    input: DecisionInput
}

/// <summary>
/// The decision graph: which step comes after which, and how to build it.
///
/// Port of registry.py. The lifepath is a small state machine, and this module
/// is its single description: adding a step, or changing its order, is one
/// edit here rather than one in the controller and another in the replay path.
/// </summary>
module Registry =

    /// step key -> how to build that step for the character as it stands
    let builders : Map<string, Character -> int -> Decision> =
        Map.ofList [
            "d1", (fun _ initialLp -> D1Attributes.create initialLp)
            "d2", (fun _ _ -> D2FactionHeritage.decision)
            "d3", (fun character _ -> Factories.d3ForFaction character.faction)
            "d4", (fun character _ -> Factories.d4ForFaction character.faction)
            "d5", (fun character _ -> Factories.d5ForFaction character.faction)
            "hub", (fun _ _ -> CareerHub.decision)
            "career", (fun character _ ->
                Factories.careerForFaction character.faction (List.length character.careers + 1))
            "iconic", (fun _ _ -> D7IconicCareer.decision)
            "iconic_fail", (fun _ _ -> D7IconicFail.decision)
            "d8", (fun _ _ -> D8FinalCustomisation.decision)
        ]

    /// step key -> the step that always follows it
    let successors : Map<string, string> =
        Map.ofList [
            "d1", "d2"
            "d2", "d3"
            "d3", "d4"
            "d4", "d5"
            "d5", "hub"
            "career", "hub"
            "iconic", "hub"
            "iconic_fail", "hub"
        ]

    /// the career hub routes to a career phase, an iconic career or the finish
    let hubTargets : string list = [ "career"; "iconic"; "d8" ]

    let firstStep = "d1"
    let lastStep = "d8"

    /// Build one step for the character as it stands now.
    let build (key: string) (character: Character) (initialLp: int) : Decision =
        match Map.tryFind key builders with
        | Some builder -> builder character initialLp
        | None -> decisionError $"Unknown decision key: {key}"

    /// Read the hub routing target out of a recorded result ("" when absent).
    let private hubTarget (record: HistoryRecord) : string =
        match record.input.result with
        | None -> ""
        | Some result ->
            match result.["target"] with
            | null -> ""
            | :? JsonValue as v ->
                match v.TryGetValue<string>() with
                | true, s -> s
                | false, _ -> ""
            | _ -> ""

    /// The key of the step that follows an applied record (None = finished).
    let nextKey (record: HistoryRecord) (character: Character) : string option =
        let key = record.key
        if key = lastStep then
            None
        elif key = "hub" then
            let target = hubTarget record
            Some (if List.contains target hubTargets then target else lastStep)
        else
            match Map.tryFind key successors with
            | Some next -> Some next
            | None -> decisionError $"Unknown decision key: {key}"
