namespace MC3.Tests

open System.IO
open System.Text.Json.Nodes
open Xunit
open MC3.Engine

/// <summary>
/// The data gateway: file loading, caching and the roll lookups (port of
/// test_tables.py).
///
/// tables.py is the only module that knows the table files, so every rule in
/// the engine is one typo away from an empty list or a silently missing row.
/// The lookups carry semantics the decisions depend on: a row may cover a list
/// of rolls, a band table may leave one end open, and a missing row is a rule
/// error with the table named in it.
/// </summary>
module TestTables =

    // ----- helpers to build JSON rows for the lookup tests -----
    let private intNode (n: int) : JsonNode = JsonValue.Create(n)

    let private obj (pairs: (string * JsonNode) list) : JsonObject =
        let o = JsonObject()
        for (k, v) in pairs do
            o.[k] <- v
        o

    let private intArray (xs: int list) : JsonNode =
        let arr = JsonArray()
        for x in xs do
            arr.Add(JsonValue.Create(x))
        arr

    let private arr (items: JsonNode list) : JsonArray =
        let a = JsonArray()
        for i in items do
            a.Add(i)
        a

    let private asObj (n: JsonNode) : JsonObject = n.AsObject()

    // ------------------------------------------------------------------
    // Loading and caching
    // ------------------------------------------------------------------

    [<Fact>]
    let ``the table dir holds the json tables`` () =
        Assert.True(Directory.Exists(Tables.tableDir))
        Assert.True(File.Exists(Path.Combine(Tables.tableDir, "attributes.json")))

    [<Fact>]
    let ``a table is loaded once and cached`` () =
        Assert.True(System.Object.ReferenceEquals(Tables.load "attributes.json", Tables.load "attributes.json"))
        Assert.True(System.Object.ReferenceEquals(Tables.load "skills.json", Tables.load "skills.json"))

    [<Fact>]
    let ``skill names match the skills table`` () =
        let fromTable =
            Tables.skills ()
            |> Seq.map (fun s -> Tables.getString "skill" (asObj s))
            |> Set.ofSeq
        Assert.Equal<Set<string>>(fromTable, Tables.skillNames)

    [<Fact>]
    let ``a variant file is found by faction name`` () =
        Assert.True(Tables.loadVariant "social_status" (Some "Capitol") |> Option.isSome)
        Assert.True(Tables.loadVariant "social_status" (Some "capitol") |> Option.isSome)

    [<Fact>]
    let ``a missing variant or faction is none`` () =
        Assert.True(Tables.loadVariant "social_status" (Some "Nowhere") |> Option.isNone)
        Assert.True(Tables.loadVariant "social_status" None |> Option.isNone)
        Assert.True(Tables.loadVariant "social_status" (Some "") |> Option.isNone)

    // ------------------------------------------------------------------
    // Roll lookups
    // ------------------------------------------------------------------

    [<Fact>]
    let ``a roll finds its row`` () =
        let row = Tables.lookup (Tables.environment ()) 3 "environment"
        Assert.True(Tables.coversRoll row 3)

    [<Fact>]
    let ``a row may cover a list of rolls`` () =
        let rows = Tables.socialStatus ()
        let expected = Tables.getString "status" (asObj rows.[1])
        for roll in [ 3; 4; 5 ] do
            let row = Tables.lookup rows roll "status"
            Assert.Equal(expected, Tables.getString "status" row)

    [<Fact>]
    let ``a missing roll names the table`` () =
        let ex = TestHelpers.throwsDecision (fun () -> Tables.lookup (Tables.environment ()) 21 "environment")
        Assert.Equal("No environment for roll 21", ex.Message)

    [<Fact>]
    let ``a band lookup covers its bounds`` () =
        let rows = Tables.damageBonus ()
        Assert.Equal(1, Tables.getInt "bonus" (Tables.boundedLookup rows 9 "bonus"))
        Assert.Equal(2, Tables.getInt "bonus" (Tables.boundedLookup rows 10 "bonus"))
        Assert.Equal(2, Tables.getInt "bonus" (Tables.boundedLookup rows 11 "bonus"))

    [<Fact>]
    let ``an open band end matches everything beyond it`` () =
        let rows = Tables.damageBonus ()
        Assert.Equal(0, Tables.getInt "bonus" (Tables.boundedLookup rows 0 "bonus"))
        Assert.Equal(5, Tables.getInt "bonus" (Tables.boundedLookup rows 16 "bonus"))
        Assert.Equal(5, Tables.getInt "bonus" (Tables.boundedLookup rows 99 "bonus"))

    [<Fact>]
    let ``a value outside every band is a rule error`` () =
        let rows = arr [ obj [ "min", intNode 10; "max", intNode 12; "value", intNode 1 ] ]
        TestHelpers.throwsDecision (fun () -> Tables.boundedLookup rows 5 "thing") |> ignore
        TestHelpers.throwsDecision (fun () -> Tables.boundedLookup rows 13 "thing") |> ignore

    // ------------------------------------------------------------------
    // coversRoll / findRow
    // ------------------------------------------------------------------

    [<Fact>]
    let ``a single roll covers only itself`` () =
        let row = obj [ "roll", intNode 4 ]
        Assert.True(Tables.coversRoll row 4)
        Assert.False(Tables.coversRoll row 5)

    [<Fact>]
    let ``a list roll covers each of its values`` () =
        let row = obj [ "roll", intArray [ 2; 3 ] ]
        Assert.True(Tables.coversRoll row 2)
        Assert.True(Tables.coversRoll row 3)
        Assert.False(Tables.coversRoll row 4)

    [<Fact>]
    let ``a row without a roll covers nothing`` () =
        Assert.False(Tables.coversRoll (obj []) 1)

    [<Fact>]
    let ``find row returns the matching row`` () =
        let rows =
            arr [ obj [ "roll", intNode 1; "name", JsonValue.Create("one") ]
                  obj [ "roll", intArray [ 2; 3 ]; "name", JsonValue.Create("two-or-three") ]
                  obj [ "roll", intNode 6; "name", JsonValue.Create("six") ] ]
        let row = Tables.findRow rows 3 |> Option.get
        Assert.Equal("two-or-three", Tables.getString "name" row)

    [<Fact>]
    let ``find row returns none when no row covers the roll`` () =
        let rows =
            arr [ obj [ "roll", intNode 1; "name", JsonValue.Create("one") ]
                  obj [ "roll", intArray [ 2; 3 ]; "name", JsonValue.Create("two-or-three") ] ]
        Assert.True(Tables.findRow rows 4 |> Option.isNone)
        Assert.True(Tables.findRow (arr []) 1 |> Option.isNone)

    [<Fact>]
    let ``find row takes the first match`` () =
        let rows =
            arr [ obj [ "roll", intArray [ 1; 2 ]; "name", JsonValue.Create("first") ]
                  obj [ "roll", intNode 2; "name", JsonValue.Create("second") ] ]
        let row = Tables.findRow rows 2 |> Option.get
        Assert.Equal("first", Tables.getString "name" row)

    // ------------------------------------------------------------------
    // Character tables
    // ------------------------------------------------------------------

    [<Fact>]
    let ``attributes have a name and a start value`` () =
        for a in Tables.attributes () do
            let row = asObj a
            Assert.False(System.String.IsNullOrEmpty (Tables.getString "name" row))
            Assert.True(row.["value"] |> Option.ofObj |> Option.isSome)

    [<Fact>]
    let ``every skill belongs to an attribute`` () =
        let attributeNames =
            Tables.attributes () |> Seq.map (fun a -> Tables.getString "name" (asObj a)) |> Set.ofSeq
        for s in Tables.skills () do
            let row = asObj s
            let attr = Tables.getString "attribute" row
            let skillName = Tables.getString "skill" row
            Assert.True(Set.contains attr attributeNames, $"skill {skillName}")

    [<Fact>]
    let ``damage bonus grows with the attribute`` () =
        let bonuses = [ 0..29 ] |> List.map Tables.damageBonusFor
        Assert.Equal<int list>(List.sort bonuses, bonuses)
        Assert.Equal(0, bonuses.[0])

    [<Fact>]
    let ``wounds grow with physique plus strength`` () =
        let heads = [ 0..39 ] |> List.map (fun v -> Tables.getInt "head" (Tables.woundsFor v))
        Assert.Equal<int list>(List.sort heads, heads)

    [<Fact>]
    let ``a wound row covers every track`` () =
        let row = Tables.woundsFor 10
        let keys = row |> Seq.map (fun kv -> kv.Key) |> Set.ofSeq
        Assert.Equal<Set<string>>(
            Set.ofList [ "min"; "max"; "head"; "torso"; "arms"; "legs"; "serious"; "critical" ],
            keys)

    // ------------------------------------------------------------------
    // Faction tables
    // ------------------------------------------------------------------

    [<Fact>]
    let ``factions can be read by name`` () =
        Assert.Equal(5, Tables.getInt "id" (Tables.factionByName "Capitol"))

    [<Fact>]
    let ``an unknown faction is a rule error`` () =
        TestHelpers.throwsDecision (fun () -> Tables.factionByName "Nowhere") |> ignore

    [<Fact>]
    let ``the heritage table is the six corporations`` () =
        let heritage = Tables.heritageFactions ()
        Assert.Equal(6, heritage.Length)
        Assert.True(heritage |> List.forall (fun f -> Tables.getInt "id" f > 3))
        Assert.Equal<string list>(
            [ "Mishima"; "Capitol"; "Bauhaus"; "Imperial"; "Cybertronic"; "Whitestar" ],
            heritage |> List.map (fun f -> Tables.getString "name" f))

    [<Fact>]
    let ``every faction event roll names every faction`` () =
        for row in Tables.factionEvents () do
            let o = asObj row
            for f in Tables.heritageFactions () do
                let name = Tables.getString "name" f
                Assert.True(o.ContainsKey(name), $"faction event row missing {name}")

    [<Fact>]
    let ``a faction event is read by roll`` () =
        let first = Tables.getString "Capitol" (asObj (Tables.factionEvents ()).[0])
        Assert.Equal(first, Tables.factionEventFor "Capitol" 1)

    [<Fact>]
    let ``a faction event roll past the table is a rule error`` () =
        TestHelpers.throwsDecision (fun () -> Tables.factionEventFor "Capitol" 60) |> ignore

    // ------------------------------------------------------------------
    // Status tables
    // ------------------------------------------------------------------

    [<Fact>]
    let ``a faction with a variant table gets it`` () =
        let capitol = Tables.statusTable (Some "Capitol")
        Assert.False(System.Object.ReferenceEquals(capitol, Tables.socialStatus ()))
        let last = capitol |> Seq.last |> asObj |> Tables.getString "status"
        Assert.Equal("Capitalist Class", last)

    [<Fact>]
    let ``a faction without a variant gets the core table`` () =
        Assert.True(System.Object.ReferenceEquals(Tables.statusTable (Some "Freelancer"), Tables.socialStatus ()))
        Assert.True(System.Object.ReferenceEquals(Tables.statusTable None, Tables.socialStatus ()))

    [<Fact>]
    let ``the status equipment table follows the same rule`` () =
        Assert.False(System.Object.ReferenceEquals(Tables.statusEquipmentTable (Some "Capitol"), Tables.socialStatusEquipment ()))
        Assert.True(System.Object.ReferenceEquals(Tables.statusEquipmentTable (Some "Freelancer"), Tables.socialStatusEquipment ()))

    [<Fact>]
    let ``the core status table covers two dice`` () =
        for roll in 2..12 do
            let row = Tables.lookup (Tables.socialStatus ()) roll "status"
            Assert.NotNull(row)

    // ------------------------------------------------------------------
    // Education tables
    // ------------------------------------------------------------------

    [<Fact>]
    let ``every column covers one to six`` () =
        for column in [ "A"; "B"; "C" ] do
            for roll in 1..6 do
                let row = Tables.educationFor column roll
                Assert.False(System.String.IsNullOrEmpty (Tables.getString "description" row), $"{column}{roll}")

    [<Fact>]
    let ``an unknown column is a load error`` () =
        TestHelpers.throwsDecision (fun () -> Tables.education "Z") |> ignore

    [<Fact>]
    let ``an education is found by its block name`` () =
        let block = Tables.educationByName "Officer Training" |> Option.get
        Assert.Equal("Officer Training", Tables.getString "description" block)

    [<Fact>]
    let ``the faction abbreviations resolve to the core blocks`` () =
        let aliases =
            [ "Officer Trained", "Officer Training"
              "Post Graduate Technical", "Post Graduate Technical/Scientific"
              "Post Graduate Scientific", "Post Graduate Technical/Scientific"
              "Managerial Experience", "Management Experience" ]
        for (alias, core) in aliases do
            let block = Tables.educationByName alias |> Option.get
            Assert.Equal(core, Tables.getString "description" block)

    [<Fact>]
    let ``an unknown education is none`` () =
        Assert.True(Tables.educationByName "Not An Education" |> Option.isNone)

    // ------------------------------------------------------------------
    // Aspect tables
    // ------------------------------------------------------------------

    [<Fact>]
    let ``aspects have names`` () =
        let names = Tables.aspectNames ()
        Assert.NotEmpty(names)
        Assert.Contains("Aspect of Kinetics", names)

    [<Fact>]
    let ``an aspect is found by name`` () =
        let aspect = Tables.aspectByName (Some "Aspect of Kinetics") |> Option.get
        Assert.Equal("Aspect of Kinetics", Tables.getString "name" aspect)

    [<Fact>]
    let ``a missing aspect name is none`` () =
        Assert.True(Tables.aspectByName None |> Option.isNone)
        Assert.True(Tables.aspectByName (Some "Aspect of Nothing") |> Option.isNone)
