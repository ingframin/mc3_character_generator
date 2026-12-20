namespace MC3.Tests

open Xunit
open MC3.Engine

/// <summary>
/// Iconic-career prerequisite evaluation (the F# suite's TestPrerequisites
/// grouping; pins the Prerequisites module's public contract).
///
/// Prerequisites are written as text in the career tables and matched in order;
/// the first rule whose pattern matches decides. A prerequisite no rule matches
/// is MET (the permissive default). This registry is distinct from
/// Talents.prereqMet, which checks the narrow talent-tree forms.
/// </summary>
module TestPrerequisites =

    let private fresh () : Character = Character.defaultCharacter

    [<Fact>]
    let ``a faction prereq checks birth faction or affiliation`` () =
        let capitol = { fresh () with faction = Some "Capitol" }
        Assert.True(Prerequisites.prereqMet capitol "Capitol")
        Assert.False(Prerequisites.prereqMet capitol "Bauhaus")
        // an affiliation also satisfies the membership check
        let joined = { fresh () with affiliation = Some "Brotherhood" }
        Assert.True(Prerequisites.prereqMet joined "Brotherhood")

    [<Fact>]
    let ``a criminal record prereq checks the capitol record`` () =
        Assert.False(Prerequisites.prereqMet (fresh ()) "Criminal Record")
        let c = fresh () |> Character.gainCriminalRecord
        Assert.True(Prerequisites.prereqMet c "Criminal Record")

    [<Fact>]
    let ``a fame prereq gates on the rating`` () =
        Assert.False(Prerequisites.prereqMet (fresh ()) "Fame 3+")
        let c = fresh () |> Character.addFame 3
        Assert.True(Prerequisites.prereqMet c "Fame 3+")

    [<Fact>]
    let ``an unmatched prereq is met by default`` () =
        // the permissive last resort: no rule matches, so it passes
        Assert.True(Prerequisites.prereqMet (fresh ()) "Some Entirely Unknown Requirement ZZZ")

    [<Fact>]
    let ``any of is met when either part is met`` () =
        let capitol = { fresh () with faction = Some "Capitol" }
        Assert.True(Prerequisites.prereqMet capitol "Any of Capitol, Bauhaus")
        Assert.False(Prerequisites.prereqMet (fresh ()) "Any of Capitol, Bauhaus")
