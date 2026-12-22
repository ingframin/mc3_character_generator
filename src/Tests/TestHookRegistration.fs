namespace MC3.Tests

open System
open Xunit
open MC3.Engine
open MC3.Engine.Decisions

/// Verifies that the Heretic/Brotherhood hook registration bug is fixed.
///
/// F# compiles top-level 'do' bindings into startup classes named
/// &lt;StartupCode$Engine&gt;.$ModuleName (single top-level type names).
/// Their static constructors are NOT triggered by calling module functions.
/// Lifepath.forceHookModules runs them explicitly via
/// RuntimeHelpers.RunClassConstructor.
///
/// These tests verify behaviorally: when hooks are NOT registered, the
/// CareerHooks accessor functions return their None defaults. When registered,
/// they dispatch to the real Heretic/Brotherhood functions.
module TestHookRegistration =

    /// Make a character a Heretic by setting affiliation.
    let private makeHeretic (c: Character) : Character =
        { c with affiliation = Some "Heretic" }

    [<Fact>]
    let ``Heretic careerEvents hook dispatches to Heretic.fs for a Heretic character`` () =
        let lp = Lifepath.create 5 false false false
        let heretic = makeHeretic lp.character
        let rng = Random(42)
        let result = CareerHooks.hereticCareerEvents rng heretic
        // When registered: Heretic.careerEvents rolls phase events for a
        // Heretic, producing non-empty output. When NOT registered: empty.
        Assert.True(result.Count > 0,
            "Heretic careerEvents returned empty — hook NOT registered. " +
            "The startup class constructor did not run.")

    [<Fact>]
    let ``Heretic careerEvents returns empty for non-Heretic even when registered`` () =
        let lp = Lifepath.create 5 false false false
        let rng = Random(42)
        let result = CareerHooks.hereticCareerEvents rng lp.character
        Assert.Equal(0, result.Count)

    [<Fact>]
    let ``Heretic careerResult hook dispatches to Heretic.fs for Sacristan`` () =
        let lp = Lifepath.create 5 false false false
        // When NOT registered: decisionError "Unknown career: Sacristan"
        // When registered: Heretic.careerResult looks up the career table row
        let result = CareerHooks.hereticCareerResult "Sacristan"
        Assert.NotNull(result)
        Assert.True(result.ContainsKey("career"),
            "hereticCareerResult returned a result without 'career' key")

    [<Fact>]
    let ``Startup classes for Heretic and Brotherhood exist with expected names`` () =
        let lp = Lifepath.create 5 false false false
        let asm = typeof<Character>.Assembly
        for typeName in [ "<StartupCode$Engine>.$Heretic"
                          "<StartupCode$Engine>.$Brotherhood" ] do
            let t = asm.GetType(typeName)
            Assert.True(not (isNull t), $"Startup class {typeName} not found")
