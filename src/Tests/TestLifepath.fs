namespace MC3.Tests

open System
open System.Text.Json.Nodes
open Xunit
open MC3.Engine
open MC3.Engine.Decisions

/// <summary>
/// The lifepath controller: Life point charging, commands, undo, replay
/// (port of test_lifepath.py).
///
/// Every frontend goes through this controller, so its guards are the only
/// thing between a posted form and a corrupted character: a charge must be
/// rolled back when the action it paid for fails, a step may not be rolled
/// twice, and undo must restore the character by replaying the history.
///
/// The guard tests drive a stub Decision (a step whose capabilities the tests
/// control one at a time) injected as the current step, so no table has to be
/// read. The undo/replay/serialization tests use the real Decision 1.
/// </summary>
module TestLifepath =

    // ------------------------------------------------------------------
    // A stub decision whose capabilities the tests drive one at a time
    // ------------------------------------------------------------------

    /// A stub step. `fail` makes roll/pick raise (to test charge rollback);
    /// `testPassed` controls the entry-test outcome.
    let private stubDecision (fail: bool ref) (testPassed: bool ref) : Decision =
        let objWith (key: string) (value: string) =
            let o = JsonObject()
            o.[key] <- JsonBuild.strNode value
            o
        { Decision.baseDecision "stub" "Stub Step" "" with
            canRoll = true
            options = Some (fun _ ->
                [ { id = "pick-me"; label = "Pick me"; lp = 1; action = "pick"; note = None }
                  { id = "roll-a"; label = "Roll A"; lp = 2; action = "roll"; note = None }
                  { id = "too-dear"; label = "Too dear"; lp = 99; action = "pick"; note = None } ])
            roll = Some (fun _ ->
                if fail.Value then decisionError "the table has no row for this roll"
                objWith "rolled" "the step's own table")
            pick = Some (fun _ optionId ->
                if fail.Value then decisionError "the table has no such row"
                objWith "picked" optionId)
            rollTarget = Some (fun _ target -> objWith "rolled" target)
            rerolls = Some (fun _ -> [ { id = "result"; label = "Re-roll"; lp = 1 } ])
            reroll = Some (fun _ rerollId -> objWith "rerolled" rerollId)
            extraActions = Some (fun _ -> [ { id = "vow"; label = "Take a vow"; lp = 0 } ])
            runExtra = Some (fun _ _ -> None)
            runTest = Some (fun _ _ ->
                let detail = JsonObject()
                detail.["lp_spent"] <- JsonBuild.intNode 0
                { passed = testPassed.Value; detail = detail })
            apply = fun c _ -> c }

    /// A lifepath whose current step is the stub decision.
    let private stubState (decision: Decision) : LifepathState =
        let s = Lifepath.create 5 false false false
        { s with currentDecision = Some decision; currentState = DecisionState.initial }

    let private newStub () =
        let fail = ref false
        let testPassed = ref true
        fail, testPassed, stubState (stubDecision fail testPassed)

    // ------------------------------------------------------------------
    // Life point charging
    // ------------------------------------------------------------------

    [<Fact>]
    let ``nothing is committed at first`` () =
        let _, _, s = newStub ()
        Assert.Equal(0, s.currentState.pendingLp)
        Assert.Equal(5, Lifepath.lpAvailable s)

    [<Fact>]
    let ``a pick charges its cost against the available points`` () =
        let _, _, s = newStub ()
        let s1 = Lifepath.claimOption s "pick-me"
        Assert.Equal(1, s1.currentState.pendingLp)
        Assert.Equal(4, Lifepath.lpAvailable s1)
        // the character is charged only when the step is applied
        Assert.Equal(5, s1.character.lifePoints)

    [<Fact>]
    let ``a roll target is rolled and charged`` () =
        let _, _, s = newStub ()
        let s1 = Lifepath.claimOption s "roll-a"
        Assert.Equal(2, s1.currentState.pendingLp)
        Assert.Equal(Some "roll-a", s1.currentState.result |> Option.map (fun r -> Tables.getString "rolled" r))

    [<Fact>]
    let ``an unaffordable option is refused`` () =
        let _, _, s = newStub ()
        let ex = TestHelpers.throwsDecision (fun () -> Lifepath.claimOption s "too-dear")
        Assert.Equal("Not enough Life points (5 left) for Stub Step", ex.Message)
        Assert.Equal(0, s.currentState.pendingLp)

    [<Fact>]
    let ``a failed action does not keep its charge`` () =
        let fail, _, s = newStub ()
        fail.Value <- true
        TestHelpers.throwsDecision (fun () -> Lifepath.claimOption s "pick-me") |> ignore
        // the caller's state is unchanged: the charge rolled back
        Assert.Equal(0, s.currentState.pendingLp)
        Assert.Equal(5, Lifepath.lpAvailable s)

    [<Fact>]
    let ``a second claim after the result is refused`` () =
        let _, _, s = newStub ()
        let s1 = Lifepath.claimOption s "pick-me"
        let ex = TestHelpers.throwsDecision (fun () -> Lifepath.claimOption s1 "roll-a")
        Assert.Equal("Already resolved; you cannot spend Life points after seeing the roll.", ex.Message)

    [<Fact>]
    let ``a reroll charges its cost`` () =
        let _, _, s = newStub ()
        let s1 = Lifepath.rerollResult s "result"
        Assert.Equal(1, s1.currentState.pendingLp)

    [<Fact>]
    let ``an extra action costs nothing`` () =
        let _, _, s = newStub ()
        let s1 = Lifepath.runExtraAction s "vow"
        Assert.Equal(0, s1.currentState.pendingLp)

    // ------------------------------------------------------------------
    // Command guards
    // ------------------------------------------------------------------

    [<Fact>]
    let ``a step cannot be rolled twice`` () =
        let _, _, s = newStub ()
        let s1 = Lifepath.rollCurrent s
        let ex = TestHelpers.throwsDecision (fun () -> Lifepath.rollCurrent s1)
        Assert.Equal("Already rolled; pick or apply instead.", ex.Message)

    [<Fact>]
    let ``an unknown option is refused`` () =
        let _, _, s = newStub ()
        let ex = TestHelpers.throwsDecision (fun () -> Lifepath.claimOption s "nope")
        Assert.Equal("Unknown option.", ex.Message)

    [<Fact>]
    let ``an unknown reroll is refused`` () =
        let _, _, s = newStub ()
        let ex = TestHelpers.throwsDecision (fun () -> Lifepath.rerollResult s "nope")
        Assert.Equal("Unknown re-roll.", ex.Message)

    [<Fact>]
    let ``an unknown extra action is refused`` () =
        let _, _, s = newStub ()
        let ex = TestHelpers.throwsDecision (fun () -> Lifepath.runExtraAction s "nope")
        Assert.Equal("Unknown action.", ex.Message)

    [<Fact>]
    let ``a finished lifepath refuses commands`` () =
        let _, _, s = newStub ()
        let finished = { s with currentDecision = None; isDone = true }
        let ex1 = TestHelpers.throwsDecision (fun () -> Lifepath.rollCurrent finished)
        Assert.Equal("The lifepath is finished", ex1.Message)
        let ex2 = TestHelpers.throwsDecision (fun () -> Lifepath.claimOption finished "pick-me")
        Assert.Equal("The lifepath is finished", ex2.Message)

    // ------------------------------------------------------------------
    // Entry test
    // ------------------------------------------------------------------

    [<Fact>]
    let ``a passed test keeps the charge and commits nothing`` () =
        let _, testPassed, s = newStub ()
        testPassed.Value <- true
        let test, s1 = Lifepath.runEntryTest s Map.empty
        Assert.True(test.passed)
        Assert.Empty(s1.history)
        Assert.Equal(None, s1.notice)

    [<Fact>]
    let ``a failed test is recorded as its own iconic_fail entry`` () =
        let _, testPassed, s = newStub ()
        testPassed.Value <- false
        let test, s1 = Lifepath.runEntryTest s Map.empty
        Assert.False(test.passed)
        Assert.Equal(1, s1.history.Length)
        Assert.Equal("iconic_fail", s1.history.Head.key)
        Assert.True(s1.notice.IsSome)

    // ------------------------------------------------------------------
    // Undo and replay (using the real Decision 1)
    // ------------------------------------------------------------------

    /// A legal Decision 1 answer: the table defaults, one point moved.
    let private attributeValues (s: LifepathState) : Map<string, int> =
        let values = s.character.attributes
        let names = values |> Map.toList |> List.map fst
        let first = names.[0]
        let second = names.[1]
        values
        |> Map.add first (values.[first] - 1)
        |> Map.add second (values.[second] + 1)

    [<Fact>]
    let ``committing a step advances`` () =
        let s = Lifepath.create 5 false false false
        let s1 = Lifepath.applyCurrent s Map.empty (Some (attributeValues s))
        Assert.Equal(1, s1.history.Length)
        Assert.Equal("d2", s1.currentDecision.Value.key)
        Assert.False(s1.isDone)

    [<Fact>]
    let ``undo restores the character by replay`` () =
        let s = Lifepath.create 5 false false false
        let before = Character.toDict s.character
        let s1 = Lifepath.applyCurrent s Map.empty (Some (attributeValues s))
        TestHelpers.assertJsonNotEqual before (Character.toDict s1.character)
        let s2 = Lifepath.undo s1
        Assert.Empty(s2.history)
        Assert.Equal("d1", s2.currentDecision.Value.key)
        TestHelpers.assertJsonEqual before (Character.toDict s2.character)

    [<Fact>]
    let ``undo with no history does nothing`` () =
        let s = Lifepath.create 5 false false false
        let s1 = Lifepath.undo s
        Assert.Empty(s1.history)
        Assert.Equal("d1", s1.currentDecision.Value.key)

    [<Fact>]
    let ``rebuild reproduces the same character and is stable`` () =
        let s = Lifepath.create 5 false false false
        let s1 = Lifepath.applyCurrent s Map.empty (Some (attributeValues s))
        let expected = Character.toDict s1.character
        let s2 = Lifepath.rebuild s1
        TestHelpers.assertJsonEqual expected (Character.toDict s2.character)
        Assert.Equal(1, s2.history.Length)
        let s3 = Lifepath.rebuild s2
        TestHelpers.assertJsonEqual expected (Character.toDict s3.character)

    // ------------------------------------------------------------------
    // Serialization
    // ------------------------------------------------------------------

    [<Fact>]
    let ``the export has the documented shape`` () =
        let s = Lifepath.create 5 false false false
        let s1 = Lifepath.applyCurrent s Map.empty (Some (attributeValues s))
        let data = Lifepath.toDict s1
        Assert.Equal(5, Tables.getInt "initial_lp" data)
        Assert.False(match data.["free"] with :? JsonValue as v -> v.GetValue<bool>() | _ -> true)
        Assert.True(data.ContainsKey("history"))
        Assert.True(data.ContainsKey("character"))
        Assert.True(data.ContainsKey("done"))
        Assert.True(data.ContainsKey("point_buy"))

    [<Fact>]
    let ``a round trip restores the character and the step`` () =
        let s = Lifepath.create 5 false false false
        let s1 = Lifepath.applyCurrent s Map.empty (Some (attributeValues s))
        let json = (Lifepath.toDict s1).ToJsonString()
        let restored = Lifepath.fromDict (JsonNode.Parse(json) :?> JsonObject)
        TestHelpers.assertJsonEqual (Character.toDict s1.character) (Character.toDict restored.character)
        Assert.Equal(s1.history.Length, restored.history.Length)
        Assert.Equal(s1.currentDecision.Value.key, restored.currentDecision.Value.key)
        Assert.Equal(s1.initialLp, restored.initialLp)
        Assert.Equal(s1.isDone, restored.isDone)

    [<Fact>]
    let ``a round trip keeps the point buy flag`` () =
        let s = Lifepath.create 12 true false false
        let json = (Lifepath.toDict s).ToJsonString()
        let restored = Lifepath.fromDict (JsonNode.Parse(json) :?> JsonObject)
        Assert.True(restored.pointBuy)
        Assert.Equal(12, restored.initialLp)

    // ------------------------------------------------------------------
    // Decision 1 answers
    // ------------------------------------------------------------------

    [<Fact>]
    let ``the attribute total is checked`` () =
        let s = Lifepath.create 5 false false false
        let tooLow = s.character.attributes |> Map.map (fun _ _ -> 4)
        let ex = TestHelpers.throwsDecision (fun () -> Lifepath.applyCurrent s Map.empty (Some tooLow))
        Assert.Contains("between 40", ex.Message)

    [<Fact>]
    let ``an attribute out of range is refused`` () =
        let s = Lifepath.create 5 false false false
        let values = attributeValues s
        let name = values |> Map.toList |> List.head |> fst
        let values = Map.add name 9 values
        let ex = TestHelpers.throwsDecision (fun () -> Lifepath.applyCurrent s Map.empty (Some values))
        Assert.Contains(name, ex.Message)

    [<Fact>]
    let ``life points above forty costs one each`` () =
        let s = Lifepath.create 5 false false false
        let values = s.character.attributes |> Map.map (fun _ _ -> 5)
        let name = values |> Map.toList |> List.head |> fst
        let values = Map.add name 6 values
        let s1 = Lifepath.applyCurrent s Map.empty (Some values)
        Assert.Equal(4, s1.character.lifePoints)
