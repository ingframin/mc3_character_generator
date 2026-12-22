namespace MC3.Tests

open System
open System.Text.Json.Nodes
open Xunit
open MC3.Engine
open MC3.Engine.Decisions

/// <summary>
/// Shared utilities for the MC3 test suite.
/// </summary>
module TestHelpers =

    /// Assert that running f raises a DecisionException; returns it.
    let throwsDecision (f: unit -> 'a) : DecisionException =
        Assert.Throws<DecisionException>(System.Action(fun () -> f () |> ignore))

    /// Assert that running f raises a DecisionError with a message containing
    /// the given substring (case-insensitive).
    let throwsDecisionContaining (substring: string) (f: unit -> 'a) : unit =
        let ex = throwsDecision f
        let message = ex.Message
        Assert.True(
            message.IndexOf(substring, StringComparison.OrdinalIgnoreCase) >= 0,
            $"Expected error containing '{substring}' but got '{message}'")

    /// Assert that running f raises NotEnoughLifePoints.
    let throwsNotEnoughLifePoints (f: unit -> 'a) : unit =
        let ex = throwsDecision f
        match ex.Error with
        | NotEnoughLifePoints _ -> ()
        | other ->
            raise (Xunit.Sdk.XunitException($"Expected NotEnoughLifePoints but got {other}"))

    /// A fresh lifepath with a seeded RNG for deterministic rolls.
    let seededLifepath (seed: int) (lifePoints: int) (pointBuy: bool) (free: bool) : LifepathState =
        { Lifepath.create lifePoints pointBuy free false with rng = Random(seed) }

    /// The default attribute values (all 5s, total 40) as a values map for D1.
    let defaultAttributeValues (s: LifepathState) : Map<string, int> =
        s.character.attributes

    /// Apply Decision 1 with the default attributes; returns the new state.
    let applyD1 (s: LifepathState) : LifepathState =
        Lifepath.applyCurrent s Map.empty (Some (defaultAttributeValues s))

    /// Read a string from a JsonObject (safe).
    let getStr (key: string) (row: JsonObject) : string =
        Tables.getString key row

    /// Read an int from a JsonObject (safe).
    let getInt (key: string) (row: JsonObject) : int =
        Tables.getInt key row

    /// A JsonObject of string->string as a choices map.
    let choicesOf (pairs: (string * string) list) : Map<string, JsonNode> =
        pairs
        |> List.map (fun (k, v) -> k, JsonValue.Create(v) :> JsonNode)
        |> Map.ofList

    /// The canonical JSON text of an object. JsonObject has no structural
    /// equality (and is IEnumerable, which makes Assert.Equal ambiguous), so
    /// objects are compared by their JSON text — Character.toDict emits keys in
    /// a fixed order, so equal characters produce identical text.
    let jsonText (o: JsonObject) : string = o.ToJsonString()

    /// Assert two JsonObjects are equal by their JSON text.
    let assertJsonEqual (expected: JsonObject) (actual: JsonObject) : unit =
        Assert.Equal<string>(expected.ToJsonString(), actual.ToJsonString())

    /// Assert two JsonObjects differ by their JSON text.
    let assertJsonNotEqual (expected: JsonObject) (actual: JsonObject) : unit =
        Assert.NotEqual<string>(expected.ToJsonString(), actual.ToJsonString())
