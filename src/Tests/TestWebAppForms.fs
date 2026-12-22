namespace MC3.Tests

open System
open System.Text.Json.Nodes
open Xunit
open MC3.Engine
open MC3.Engine.Decisions
open MC3.Web

/// <summary>
/// Reading posted forms and dispatching the posted action (port of
/// test_webapp_forms.py).
///
/// These two adapters sit between HTTP and the controller, so a mistake here
/// is invisible to the rules tests: a multi-select read as a scalar, an
/// unparsable number swallowed, or an action routed to the wrong lifepath
/// command. The Python tests use Werkzeug's MultiDict and stub decisions; here
/// FormData plays the MultiDict role and a stub Decision supplies the specs.
/// </summary>
module TestWebAppForms =

    /// The choice specs the stub decision declares (mirrors the Python SPECS).
    let private specs =
        [ { Choices.defaultSpec with name = "mode"; label = "Mode"; kind = ChoiceKind.Select }
          { Choices.defaultSpec with name = "picks"; label = "Picks"; kind = ChoiceKind.Multi }
          { Choices.defaultSpec with name = "age"; label = "Age"; kind = ChoiceKind.Number }
          { Choices.defaultSpec with name = "note"; label = "Note"; kind = ChoiceKind.Text } ]

    let private specStub (answersAttributes: bool) : Decision =
        { Decision.baseDecision "stub" "Stub" "" with
            answersAttributes = answersAttributes
            choices = Some (fun _ -> specs) }

    let private ctxFor (c: Character) : DecisionContext =
        { character = c; state = DecisionState.initial; rng = Random(0); initialLp = 5 }

    /// Read a form through choicesFor and convert to a ChoiceMap for asserts.
    let private read (form: FormData) : ChoiceMap =
        let choices = Forms.choicesFor (specStub false) (ctxFor Character.defaultCharacter) form
        CareerChoices.choiceMapOf choices

    // ------------------------------------------------------------------
    // choicesFor
    // ------------------------------------------------------------------

    [<Fact>]
    let ``every posted field is read`` () =
        let form =
            FormData.ofList [ "mode", [ "roll" ]; "picks", [ "a"; "b" ]; "age", [ "3" ]; "note", [ "hello" ] ]
        let choices = read form
        Assert.Equal(ChoiceAnswer.Text "roll", choices.["mode"])
        Assert.Equal(ChoiceAnswer.Multi [ "a"; "b" ], choices.["picks"])
        Assert.Equal(ChoiceAnswer.Number 3, choices.["age"])
        Assert.Equal(ChoiceAnswer.Text "hello", choices.["note"])

    [<Fact>]
    let ``a multi select keeps every value`` () =
        let choices = read (FormData.ofList [ "picks", [ "a"; "b"; "c" ] ])
        Assert.Equal(ChoiceAnswer.Multi [ "a"; "b"; "c" ], choices.["picks"])

    [<Fact>]
    let ``an empty multi select is an empty list`` () =
        let choices = read FormData.empty
        Assert.Equal(ChoiceAnswer.Multi [], choices.["picks"])

    [<Fact>]
    let ``a number is converted`` () =
        let choices = read (FormData.ofSingles [ "age", "4" ])
        Assert.Equal(ChoiceAnswer.Number 4, choices.["age"])

    [<Fact>]
    let ``an unparsable number is kept as written`` () =
        let choices = read (FormData.ofSingles [ "age", "four" ])
        Assert.Equal(ChoiceAnswer.Text "four", choices.["age"])

    [<Fact>]
    let ``an empty number is kept as written`` () =
        let choices = read (FormData.ofSingles [ "age", "" ])
        Assert.Equal(ChoiceAnswer.Text "", choices.["age"])

    [<Fact>]
    let ``a missing field is not read at all`` () =
        let choices = read FormData.empty
        Assert.False(choices.ContainsKey("mode"))
        Assert.False(choices.ContainsKey("age"))
        Assert.False(choices.ContainsKey("note"))
        Assert.True(choices.ContainsKey("picks")) // multi always answers

    [<Fact>]
    let ``an empty string answer is kept`` () =
        let choices = read (FormData.ofSingles [ "note", "" ])
        Assert.Equal(ChoiceAnswer.Text "", choices.["note"])

    // ------------------------------------------------------------------
    // attributeValues
    // ------------------------------------------------------------------

    let private attributeForm (overrides: (string * string) list) : FormData =
        Character.defaultCharacter.attributes
        |> Map.toList
        |> List.map (fun (n, _) -> n, "5")
        |> List.map (fun (n, v) ->
            match overrides |> List.tryFind (fun (k, _) -> k = n) with
            | Some (_, ov) -> n, ov
            | None -> n, v)
        |> FormData.ofSingles

    [<Fact>]
    let ``every attribute is read as a number`` () =
        let values = Forms.attributeValues Character.defaultCharacter (attributeForm [])
        for (name, _) in Character.defaultCharacter.attributes |> Map.toList do
            Assert.Equal(5, values.[name])

    [<Fact>]
    let ``a non-number names the attribute`` () =
        TestHelpers.throwsDecisionContaining "Physique must be a number."
            (fun () -> Forms.attributeValues Character.defaultCharacter (attributeForm [ "Physique", "strong" ]))
        |> ignore

    // ------------------------------------------------------------------
    // readAnswers
    // ------------------------------------------------------------------

    [<Fact>]
    let ``a normal step returns no attribute values`` () =
        let choices, values =
            Forms.readAnswers (specStub false) (ctxFor Character.defaultCharacter)
                (FormData.ofList [ "mode", [ "roll" ]; "picks", [ "a" ] ])
        Assert.Equal(ChoiceAnswer.Text "roll", (CareerChoices.choiceMapOf choices).["mode"])
        Assert.Equal(None, values)

    [<Fact>]
    let ``decision one also returns the attribute values`` () =
        let form =
            [ "mode", [ "roll" ]; "picks", [] ]
            @ (Character.defaultCharacter.attributes |> Map.toList |> List.map (fun (n, _) -> n, [ "5" ]))
            |> FormData.ofList
        let choices, values =
            Forms.readAnswers (specStub true) (ctxFor Character.defaultCharacter) form
        Assert.True(values.IsSome)
        Assert.Equal(Character.defaultCharacter.attributes.Count, values.Value.Count)

    // ------------------------------------------------------------------
    // dispatch
    // ------------------------------------------------------------------

    /// A stub step the dispatch tests drive, injected as the current decision.
    /// It is keyed "d8" (the last step) so that committing it advances to
    /// "finished" via Registry.nextKey without building a real successor —
    /// an unregistered key would make advance raise "Unknown decision key".
    let private dispatchStub : Decision =
        let objWith (key: string) (value: string) =
            let o = JsonObject()
            o.[key] <- JsonBuild.strNode value
            o
        { Decision.baseDecision "d8" "Stub Step" "" with
            canRoll = true
            choices = Some (fun _ -> specs)
            options = Some (fun _ ->
                [ { id = "A|Soldier"; label = "Soldier"; lp = 1; action = "pick"; note = None } ])
            roll = Some (fun _ -> objWith "rolled" "yes")
            pick = Some (fun _ optionId -> objWith "picked" optionId)
            rerolls = Some (fun _ -> [ { id = "result"; label = "Re-roll"; lp = 1 } ])
            reroll = Some (fun _ id -> objWith "rerolled" id)
            extraActions = Some (fun _ -> [ { id = "vow"; label = "Vow"; lp = 0 } ])
            runExtra = Some (fun _ _ -> None)
            runTest = Some (fun _ _ -> { passed = true; detail = JsonObject() })
            apply = fun c _ -> c }

    let private dispatchState () : LifepathState =
        let s = Lifepath.create 5 false false false
        { s with currentDecision = Some dispatchStub; currentState = DecisionState.initial }

    [<Fact>]
    let ``an unknown action is refused`` () =
        let ex = TestHelpers.throwsDecision (fun () -> Actions.dispatch (dispatchState ()) (Some "explode") FormData.empty)
        Assert.Equal("Unknown action.", ex.Message)

    [<Fact>]
    let ``a missing action is refused`` () =
        TestHelpers.throwsDecision (fun () -> Actions.dispatch (dispatchState ()) None FormData.empty) |> ignore

    [<Fact>]
    let ``roll rolls and asks for a redraw`` () =
        let advanced, s = Actions.dispatch (dispatchState ()) (Some "roll") FormData.empty
        Assert.False(advanced)
        Assert.True(s.currentState.result.IsSome)

    [<Fact>]
    let ``option claims the posted option`` () =
        let form = FormData.ofSingles [ "option_id", "A|Soldier" ]
        let advanced, s = Actions.dispatch (dispatchState ()) (Some "option") form
        Assert.False(advanced)
        Assert.Equal(1, s.currentState.pendingLp)

    [<Fact>]
    let ``reroll uses the posted reroll id`` () =
        let form = FormData.ofSingles [ "reroll_id", "result" ]
        let advanced, s = Actions.dispatch (dispatchState ()) (Some "reroll") form
        Assert.False(advanced)
        Assert.Equal(1, s.currentState.pendingLp)

    [<Fact>]
    let ``extra runs the posted action`` () =
        let form = FormData.ofSingles [ "extra_id", "vow" ]
        let advanced, _ = Actions.dispatch (dispatchState ()) (Some "extra") form
        Assert.False(advanced)

    [<Fact>]
    let ``a passed entry test asks for a redraw`` () =
        let advanced, _ = Actions.dispatch (dispatchState ()) (Some "test") FormData.empty
        Assert.False(advanced)

    [<Fact>]
    let ``apply reads the answers and commits`` () =
        // the real flow rolls (or picks) before applying; record refuses a
        // step with no result, so roll first
        let _, rolled = Actions.dispatch (dispatchState ()) (Some "roll") FormData.empty
        let form = FormData.ofList [ "mode", [ "roll" ]; "picks", [ "a" ] ]
        let advanced, s = Actions.dispatch rolled (Some "apply") form
        Assert.True(advanced)
        Assert.Equal(1, s.history.Length)
