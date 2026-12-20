namespace MC3.Tests

open Xunit
open MC3.Engine

/// <summary>
/// The per-faction state transitions (the F# suite's TestFactionState
/// grouping; the Python test_faction_state.py drives the same rules through
/// the state objects). Each faction keeps its own record on the Character, and
/// every transition also appends its journal line to the shared background so
/// the sheet shows one timeline. These tests drive the Character-level wrappers
/// and pin the state fields and the log lines.
/// </summary>
module TestFactionState =

    let private fresh () : Character = Character.defaultCharacter

    // ------------------------------------------------------------------
    // Capitol: Fame and Criminal Record
    // ------------------------------------------------------------------

    [<Fact>]
    let ``fame increases and is logged`` () =
        let c = fresh () |> Character.addFame 2
        Assert.Equal(2, c.capitol.fame)
        Assert.Contains("Fame +2 (now 2)", c.background)

    [<Fact>]
    let ``fame never drops below zero`` () =
        let c = fresh () |> Character.addFame 1 |> Character.addFame -5
        Assert.Equal(0, c.capitol.fame)

    [<Fact>]
    let ``a criminal record zeroes fame and is logged once`` () =
        let c = fresh () |> Character.addFame 3 |> Character.gainCriminalRecord
        Assert.True(c.capitol.criminalRecord)
        Assert.Equal(0, c.capitol.fame)
        Assert.True(c.background |> List.exists (fun l -> l.Contains("Gained a Criminal Record")))
        // gaining it again does not log a second time
        let c2 = c |> Character.gainCriminalRecord
        Assert.Equal(1, c2.background |> List.filter (fun l -> l.Contains("Gained a Criminal Record")) |> List.length)

    // ------------------------------------------------------------------
    // Mishima: persecution
    // ------------------------------------------------------------------

    [<Fact>]
    let ``a persecution records its reason`` () =
        let c = fresh () |> Character.addPersecution "a samurai enemy"
        Assert.Contains("a samurai enemy", c.mishima.persecutedReasons)

    // ------------------------------------------------------------------
    // Imperial: clan and family
    // ------------------------------------------------------------------

    [<Fact>]
    let ``set clan records the clan and family`` () =
        let c = fresh () |> Character.setClan "Von Hölle" "House" true
        Assert.Equal(Some "Von Hölle", c.imperial.clan)
        Assert.Equal(Some "House", c.imperial.family)

    // ------------------------------------------------------------------
    // Brotherhood: vows
    // ------------------------------------------------------------------

    [<Fact>]
    let ``taking a vow records it`` () =
        let c = fresh () |> Character.takeVow "The Vow of Silence"
        Assert.Contains("The Vow of Silence", c.brotherhood.vows)

    // ------------------------------------------------------------------
    // Heretic: joining a cult
    // ------------------------------------------------------------------

    [<Fact>]
    let ``joining records the patron cult`` () =
        let c = fresh () |> Character.joinHeretic "The Red Apostle" "An Ally"
        Assert.Equal(Some "The Red Apostle", c.heretic.cult)

    // ------------------------------------------------------------------
    // Whitestar: commendations
    // ------------------------------------------------------------------

    [<Fact>]
    let ``commendations accumulate`` () =
        let c = fresh () |> Character.addCommendations 2 "bravery"
        Assert.Equal(2, c.whitestar.commendations)
