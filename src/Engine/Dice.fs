namespace MC3.Engine

open System

/// <summary>
/// The dice the lifepath rules roll: d6 for most tables, d20 for career
/// success, mishaps and the remaining tables.
/// Randomness is injectable for testability: pass a System.Random instance,
/// or use the default shared instance for production.
/// </summary>
module Dice =

    let private defaultRng = Random.Shared

    /// Roll a single d6 (1-6).
    let d6 (rng: Random) = rng.Next(1, 7)

    /// Roll a single d20 (1-20).
    let d20 (rng: Random) = rng.Next(1, 21)

    /// Roll a single d6 using the shared RNG.
    let d6Default () = d6 defaultRng

    /// Roll a single d20 using the shared RNG.
    let d20Default () = d20 defaultRng

    /// One uniform choice among the options, whatever their number.
    /// Prefer this to `options.[rng.Next() % options.Length]`: that form
    /// skews the distribution unless the die size divides the list.
    let pick (rng: Random) (options: 'T list) : 'T =
        if List.isEmpty options then
            invalidArg "options" "Cannot pick from an empty list"
        options.[rng.Next(0, options.Length)]

    /// Pick using the shared RNG.
    let pickDefault (options: 'T list) : 'T = pick defaultRng options

    /// Roll 2d20 (sum of two d20 rolls), used for event tables.
    let d20x2 (rng: Random) = d20 rng + d20 rng

    /// Roll 2d6 (sum of two d6 rolls), used for status tables.
    let d6x2 (rng: Random) = d6 rng + d6 rng
