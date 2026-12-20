namespace MC3.Tests

open Xunit
open MC3.Engine
open MC3.Engine.Decisions

/// <summary>
/// The choice-spec helpers every decision validates its answers with (port of
/// test_choices.py).
///
/// These are pure functions over the specs the decisions declare, so the
/// contract is narrow: what counts as a missing answer, an invalid option, a
/// duplicate, and which specs share a point budget or must not answer the same.
///
/// The Python helpers read plain dicts; the F# port is typed (ChoiceMap of
/// ChoiceAnswer, ChoiceSpec records), so the tests build those types — the
/// validated rules and error messages are identical.
/// </summary>
module TestChoices =

    let private spec (name: string) =
        { Choices.defaultSpec with name = name; label = name }

    let private text (s: string) : ChoiceAnswer = ChoiceAnswer.Text s

    // ------------------------------------------------------------------
    // choiceValue
    // ------------------------------------------------------------------

    [<Fact>]
    let ``the answer is returned`` () =
        let choices = Map.ofList [ "mode", text "roll" ]
        Assert.Equal(ChoiceAnswer.Text "roll", Choices.choiceValue choices "mode" None)

    [<Fact>]
    let ``a missing answer is a rule error`` () =
        // an absent key, and an empty string, both count as missing
        for choices in [ Map.empty; Map.ofList [ "mode", text "" ] ] do
            let ex = TestHelpers.throwsDecision (fun () -> Choices.choiceValue choices "mode" None)
            Assert.Equal("Missing choice: mode", ex.Message)

    [<Fact>]
    let ``a value outside the spec options is refused`` () =
        let s = { spec "mode" with options = [ "roll"; "pick" ] }
        let choices = Map.ofList [ "mode", text "buy" ]
        let ex = TestHelpers.throwsDecision (fun () -> Choices.choiceValue choices "mode" (Some s))
        Assert.Equal("Invalid choice for mode: buy", ex.Message)

    [<Fact>]
    let ``a value inside the spec options is accepted`` () =
        let s = { spec "mode" with options = [ "roll"; "pick" ] }
        let choices = Map.ofList [ "mode", text "pick" ]
        Assert.Equal(ChoiceAnswer.Text "pick", Choices.choiceValue choices "mode" (Some s))

    [<Fact>]
    let ``a spec without options accepts any value`` () =
        let choices = Map.ofList [ "n", ChoiceAnswer.Number 3 ]
        Assert.Equal(ChoiceAnswer.Number 3, Choices.choiceValue choices "n" (Some (spec "n")))

    // ------------------------------------------------------------------
    // multiValues
    // ------------------------------------------------------------------

    let private multiSpec =
        { spec "picks" with label = "Attribute picks"; count = Some 2; options = [ "a"; "b"; "c" ] }

    [<Fact>]
    let ``the answers are returned`` () =
        let choices = Map.ofList [ "picks", ChoiceAnswer.Multi [ "a"; "c" ] ]
        Assert.Equal<string list>([ "a"; "c" ], Choices.multiValues choices multiSpec true)

    [<Fact>]
    let ``a single answer is coerced to a list`` () =
        let choices = Map.ofList [ "picks", text "a" ]
        let s = { multiSpec with count = Some 1 }
        Assert.Equal<string list>([ "a" ], Choices.multiValues choices s true)

    [<Fact>]
    let ``the exact count is enforced`` () =
        let choices = Map.ofList [ "picks", ChoiceAnswer.Multi [ "a" ] ]
        let ex = TestHelpers.throwsDecision (fun () -> Choices.multiValues choices multiSpec true)
        Assert.Equal("Choose exactly 2 for Attribute picks", ex.Message)

    [<Fact>]
    let ``duplicates are refused`` () =
        let choices = Map.ofList [ "picks", ChoiceAnswer.Multi [ "a"; "a" ] ]
        let ex = TestHelpers.throwsDecision (fun () -> Choices.multiValues choices multiSpec true)
        Assert.Equal("Duplicate choice for picks", ex.Message)

    [<Fact>]
    let ``a value outside the options is refused`` () =
        let choices = Map.ofList [ "picks", ChoiceAnswer.Multi [ "a"; "z" ] ]
        TestHelpers.throwsDecision (fun () -> Choices.multiValues choices multiSpec true) |> ignore

    [<Fact>]
    let ``without a count any number is accepted`` () =
        let choices = Map.ofList [ "picks", ChoiceAnswer.Multi [ "a"; "b"; "c" ] ]
        let s = { multiSpec with count = None }
        Assert.Equal<string list>([ "a"; "b"; "c" ], Choices.multiValues choices s true)

    [<Fact>]
    let ``a non-exact read skips the count`` () =
        let choices = Map.ofList [ "picks", ChoiceAnswer.Multi [ "a" ] ]
        Assert.Equal<string list>([ "a" ], Choices.multiValues choices multiSpec false)

    [<Fact>]
    let ``no answer at all is empty`` () =
        let s = { multiSpec with count = None }
        Assert.Equal<string list>([], Choices.multiValues Map.empty s true)

    // ------------------------------------------------------------------
    // exclusivePairs
    // ------------------------------------------------------------------

    [<Fact>]
    let ``a declared pair is reported`` () =
        let specs =
            [ { spec "first" with distinctFrom = Some "second" }
              spec "second" ]
        Assert.Equal<(string * string) list>([ ("first", "second") ], Choices.exclusivePairs specs)

    [<Fact>]
    let ``a declaration naming a missing spec is ignored`` () =
        let specs = [ { spec "first" with distinctFrom = Some "gone" } ]
        Assert.Equal<(string * string) list>([], Choices.exclusivePairs specs)

    [<Fact>]
    let ``specs without declarations report nothing`` () =
        Assert.Equal<(string * string) list>([], Choices.exclusivePairs [ spec "a"; spec "b" ])

    // ------------------------------------------------------------------
    // budgetGroups
    // ------------------------------------------------------------------

    [<Fact>]
    let ``specs sharing a budget are grouped in order`` () =
        let specs =
            [ { spec "a" with budget = Some "lp" }
              spec "b"
              { spec "c" with budget = Some "lp" }
              { spec "d" with budget = Some "promotion" } ]
        let groups = Choices.budgetGroups specs
        Assert.Equal<string list>([ "a"; "c" ], groups.["lp"] |> List.map (fun s -> s.name))
        Assert.Equal<string list>([ "d" ], groups.["promotion"] |> List.map (fun s -> s.name))

    [<Fact>]
    let ``no budgets is an empty mapping`` () =
        Assert.Empty(Choices.budgetGroups [ spec "a" ])

    // ------------------------------------------------------------------
    // talentsFor
    // ------------------------------------------------------------------

    [<Fact>]
    let ``the union of the eligible talents`` () =
        let c = Character.defaultCharacter
        let skills = Tables.skillNames |> Set.toList |> List.sort |> List.truncate 3
        let expected =
            ([], skills)
            ||> List.fold (fun acc skill ->
                (acc, Talents.eligible c skill)
                ||> List.fold (fun acc' name ->
                    if List.contains name acc' then acc' else acc' @ [ name ]))
        Assert.Equal<string list>(expected, Choices.talentsFor c skills)

    [<Fact>]
    let ``a skill listed twice adds its talents once`` () =
        let c = Character.defaultCharacter
        let skill = Tables.skillNames |> Set.toList |> List.sort |> List.head
        let once = Choices.talentsFor c [ skill ]
        let twice = Choices.talentsFor c [ skill; skill ]
        Assert.Equal<string list>(once, twice)
        Assert.Equal((Talents.eligible c skill).Length, once.Length)

    [<Fact>]
    let ``an empty skill list offers nothing`` () =
        Assert.Equal<string list>([], Choices.talentsFor Character.defaultCharacter [])
