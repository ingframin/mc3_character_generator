namespace MC3.Tests

open Xunit
open MC3.Engine

/// <summary>
/// The social status ladders and the lookups built on them (port of
/// test_status.py). Ranks are only comparable inside one faction's ladder, so
/// most of these tests are about which table a lookup consults and where the
/// fallbacks stop. The F# module keeps its rank tables private, so these pin
/// the public lookups (rankOf, isNoble, casteOf, mishimaLadderFor, shifted,
/// demoted) rather than the tables themselves.
/// </summary>
module TestStatus =

    /// The Bauhaus ladder, mirrored here because Status keeps it private.
    let private bauhausLadder =
        [ "Thrall"; "Commoner"; "Retainer"; "Nobility"
          "Noble: Great House"; "Noble: Electoral House" ]

    [<Fact>]
    let ``ranks come from the faction ladder`` () =
        Assert.Equal(5, Status.rankOf (Some "Capitol") (Some "Capitalist Class"))
        Assert.Equal(0, Status.rankOf (Some "Bauhaus") (Some "Thrall"))
        Assert.Equal(5, Status.rankOf (Some "Whitestar") (Some "Those Who Counsel"))

    [<Fact>]
    let ``the core table is used without a faction`` () =
        Assert.Equal(5, Status.rankOf None (Some "Elite"))
        Assert.Equal(0, Status.rankOf (Some "") (Some "Unemployed Underclass"))

    [<Fact>]
    let ``a faction without its own table falls back to the core one`` () =
        Assert.Equal(4, Status.rankOf (Some "Freelancer") (Some "Upper"))

    [<Fact>]
    let ``a faction table still knows the core statuses`` () =
        Assert.Equal(5, Status.rankOf (Some "Capitol") (Some "Elite"))

    [<Fact>]
    let ``an unknown status ranks as minus one`` () =
        Assert.Equal(-1, Status.rankOf (Some "Capitol") (Some "Landed Gentry"))
        Assert.Equal(-1, Status.rankOf (Some "Capitol") None)
        Assert.Equal(-1, Status.rankOf None (Some "Nonsense"))

    [<Fact>]
    let ``imperial standing is its own rank`` () =
        for rank in 0 .. 6 do
            Assert.Equal(rank, Status.rankOf (Some "Imperial") (Some $"Social Standing {rank}"))

    [<Fact>]
    let ``cybertronic ranks tiffs above vacs in every pillar`` () =
        for pillar in [ "AEM"; "RDM"; "SWI" ] do
            Assert.Equal(0, Status.rankOf (Some "Cybertronic") (Some $"VAC, {pillar}"))
            Assert.Equal(1, Status.rankOf (Some "Cybertronic") (Some $"TIFF, {pillar}"))

    [<Fact>]
    let ``the three noble statuses are noble and nothing else is`` () =
        for name in [ "Nobility"; "Noble: Great House"; "Noble: Electoral House" ] do
            Assert.True(Status.isNoble (Some name), name)
        for name in [ "Thrall"; "Commoner"; "Retainer"; "Capitalist Class" ] do
            Assert.False(Status.isNoble (Some name), name)
        Assert.False(Status.isNoble None)
        Assert.False(Status.isNoble (Some ""))

    [<Fact>]
    let ``samurai and commoner statuses map to their caste`` () =
        for name in [ "Samurai: Ronin/Life"; "Samurai (Low Shareholder)"
                      "Samurai (High Shareholder)"; "Samurai Lord" ] do
            Assert.Equal(Some "samurai", Status.casteOf (Some name))
        for name in [ "Commoner: Faceless"; "Commoner: Worker"; "Commoner: Guildsman" ] do
            Assert.Equal(Some "commoner", Status.casteOf (Some name))

    [<Fact>]
    let ``a non-mishima status has no caste`` () =
        for name in [ "Working Middle"; "Elite" ] do
            Assert.Equal(None, Status.casteOf (Some name))
        Assert.Equal(None, Status.casteOf None)

    [<Fact>]
    let ``the ladder follows the caste and unknown statuses have an empty ladder`` () =
        Assert.Equal<string list>(
            [ "Samurai: Ronin/Life"; "Samurai (Low Shareholder)"
              "Samurai (High Shareholder)"; "Samurai Lord" ],
            Status.mishimaLadderFor (Some "Samurai Lord"))
        Assert.Equal<string list>(
            [ "Commoner: Faceless"; "Commoner: Worker"; "Commoner: Guildsman" ],
            Status.mishimaLadderFor (Some "Commoner: Worker"))
        Assert.Empty(Status.mishimaLadderFor (Some "Elite"))
        Assert.Empty(Status.mishimaLadderFor None)

    [<Fact>]
    let ``shifted moves up and down and clamps at the ends`` () =
        Assert.Equal(Some "Retainer", Status.shifted (Some "Commoner") bauhausLadder 1)
        Assert.Equal(Some "Thrall", Status.shifted (Some "Retainer") bauhausLadder -2)
        Assert.Equal(Some "Thrall", Status.shifted (Some "Thrall") bauhausLadder -5)
        Assert.Equal(Some "Noble: Electoral House",
                     Status.shifted (Some "Noble: Electoral House") bauhausLadder 5)

    [<Fact>]
    let ``a status off the ladder shifts to nothing`` () =
        Assert.Equal(None, Status.shifted (Some "Elite") bauhausLadder 1)
        Assert.Equal(None, Status.shifted None bauhausLadder 1)
        Assert.Equal(None, Status.shifted (Some "Thrall") [] 1)

    [<Fact>]
    let ``demoted moves one category down with Thrall as the floor`` () =
        Assert.Equal(Some "Noble: Great House", Status.demoted (Some "Noble: Electoral House"))
        Assert.Equal(Some "Commoner", Status.demoted (Some "Retainer"))
        Assert.Equal(Some "Thrall", Status.demoted (Some "Thrall"))
        Assert.Equal(None, Status.demoted (Some "Elite"))
        Assert.Equal(None, Status.demoted (Some "Samurai Lord"))
        Assert.Equal(None, Status.demoted None)

    [<Fact>]
    let ``the imperial ladder is ordered by rank`` () =
        // imperialLadder was made public; it must list Social Standing 0..6 in order
        Assert.Equal<string list>([0..6] |> List.map (fun r -> $"Social Standing {r}"), Status.imperialLadder)

    [<Fact>]
    let ``every faction ladder starts at rank zero`` () =
        // the lowest rank in each faction table is 0 (checked through rankOf)
        Assert.Equal(0, Status.rankOf (Some "Mishima") (Some "Commoner: Faceless"))
        Assert.Equal(0, Status.rankOf (Some "Capitol") (Some "Underclass"))
        Assert.Equal(0, Status.rankOf (Some "Bauhaus") (Some "Thrall"))
        Assert.Equal(0, Status.rankOf (Some "Cybertronic") (Some "VAC, AEM"))
        Assert.Equal(0, Status.rankOf (Some "Imperial") (Some "Social Standing 0"))
        Assert.Equal(0, Status.rankOf (Some "Whitestar") (Some "Those Who Gather"))
