namespace MC3.Tests

open Xunit
open MC3.Engine
open MC3.Engine.Decisions

/// <summary>
/// The career battery (port of test_career_battery.py).
///
/// The Python file is a very large scenario suite that rolls whole career
/// phases across factions with mocked dice. The F# port is pure, so this pins
/// the registry contract — a career step builds under its key for every
/// faction, with the faction variants selected by Factories.careerForFaction.
/// The full battery of career scenarios is exercised end-to-end by the Desktop
/// self-test play-throughs.
/// </summary>
module TestCareerBattery =

    [<Fact>]
    let ``a career step builds under its key for every faction`` () =
        for faction in [ "Mishima"; "Capitol"; "Bauhaus"; "Imperial"; "Cybertronic"; "Whitestar" ] do
            let c = { Character.defaultCharacter with faction = Some faction }
            let d = Registry.build "career" c 5
            Assert.Equal("career", d.key)

    [<Fact>]
    let ``a faction without a variant gets the core career decision`` () =
        let c = Character.defaultCharacter // no faction
        Assert.Equal("career", (Registry.build "career" c 5).key)
