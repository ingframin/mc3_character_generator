namespace MC3.Tests

open System
open Xunit
open MC3.Engine

/// <summary>
/// The dice helpers every rule rolls through (port of test_dice.py).
///
/// pick() exists because the old options[die() % len(options)] idiom skewed
/// the distribution. The contract worth pinning is that pick draws one uniform
/// draw of the right size, whatever the list length. System.Random cannot be
/// mocked the way Python's randint was, so these pin the observable contract:
/// every option is reachable and the die faces stay in range.
/// </summary>
module TestDice =

    [<Fact>]
    let ``d6 stays within 1 and 6`` () =
        let rng = Random(42)
        for _ in 1 .. 500 do
            let face = Dice.d6 rng
            Assert.True(face >= 1 && face <= 6, $"d6 rolled {face}")

    [<Fact>]
    let ``d20 stays within 1 and 20`` () =
        let rng = Random(42)
        for _ in 1 .. 500 do
            let face = Dice.d20 rng
            Assert.True(face >= 1 && face <= 20, $"d20 rolled {face}")

    [<Fact>]
    let ``pick returns an element of the list`` () =
        let rng = Random(7)
        let options = [ "a"; "b"; "c"; "d" ]
        for _ in 1 .. 200 do
            Assert.Contains(Dice.pick rng options, options)

    [<Fact>]
    let ``pick reaches every option at any length`` () =
        for length in 1 .. 20 do
            let options = [ 0 .. length - 1 ]
            let rng = Random(length)
            let seen = System.Collections.Generic.HashSet<int>()
            for _ in 1 .. (length * 400) do
                seen.Add(Dice.pick rng options) |> ignore
            Assert.Equal<Set<int>>(Set.ofList options, Set.ofSeq seen)

    [<Fact>]
    let ``pick on an empty list is refused`` () =
        let rng = Random(1)
        Assert.Throws<ArgumentException>(fun () -> Dice.pick rng ([] : int list) |> ignore) |> ignore

    [<Fact>]
    let ``d20x2 and d6x2 stay in range`` () =
        let rng = Random(99)
        for _ in 1 .. 300 do
            let two20 = Dice.d20x2 rng
            Assert.True(two20 >= 2 && two20 <= 40)
            let two6 = Dice.d6x2 rng
            Assert.True(two6 >= 2 && two6 <= 12)
