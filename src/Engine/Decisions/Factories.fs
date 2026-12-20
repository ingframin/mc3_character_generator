namespace MC3.Engine.Decisions

open MC3.Engine

/// <summary>
/// Faction-variant factories (the bifurcation point of the lifepath).
///
/// Port of factories.py. Each step a faction source book may replace has one
/// match here, keyed by the faction name in tables/factions_heritage.json.
/// Adding a variant is one case and one module reference; the step's own
/// builder in Registry is untouched.
/// </summary>
module Factories =

    /// faction -> Decision that replaces Decision 3 (social status)
    let d3ForFaction (faction: string option) : Decision =
        match faction with
        | Some "Mishima" -> D3MishimaSocialStatus.decision
        | Some "Capitol" -> D3CapitolSocialStatus.decision
        | Some "Bauhaus" -> D3BauhausSocialStatus.decision
        | Some "Cybertronic" -> D3CybertronicSocialStatus.decision
        | Some "Imperial" -> D3ImperialClan.decision
        | Some "Whitestar" -> D3WhitestarSocialStatus.decision
        | _ -> D3SocialStatus.decision

    /// faction -> Decision that replaces Decision 4 (environment)
    let d4ForFaction (faction: string option) : Decision =
        match faction with
        | Some "Imperial" -> D4ImperialEnvironment.decision
        | Some "Whitestar" -> D4WhitestarEnvironment.decision
        | _ -> D4Environment.decision

    /// faction -> Decision that replaces Decision 5 (education)
    let d5ForFaction (faction: string option) : Decision =
        match faction with
        | Some "Mishima" -> D5MishimaEducation.decision
        | Some "Capitol" -> D5CapitolEducation.decision
        | Some "Bauhaus" -> D5BauhausEducation.decision
        | Some "Cybertronic" -> D5CybertronicEducation.decision
        | Some "Imperial" -> D5ImperialEducation.decision
        | Some "Whitestar" -> D5WhitestarEducation.decision
        | _ -> D5Education.decision

    /// faction -> Decision that replaces a primary-career phase
    let careerForFaction (faction: string option) (phase: int) : Decision =
        match faction with
        | Some "Cybertronic" -> D6CybertronicCareer.decision phase
        | Some "Imperial" -> D6ImperialCareer.decision phase
        | Some "Whitestar" -> CareerWhitestar.decision phase
        | _ -> D6Career.decision phase
