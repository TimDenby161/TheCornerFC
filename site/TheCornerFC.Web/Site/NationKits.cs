namespace TheCornerFC.Web.Site;

// A national team's home shirt and number colours, by its name as API-Football gives it, for its
// chip on the Managers page (team_colors holds clubs only: it is filled from club line-ups).
// Fixed: a country's colours don't change with the data. A name not here gets the plain chip.
public static class NationKits
{
    public static string[]? For(string? name) =>
        name is not null && Kits.TryGetValue(name, out var k) ? Data.KitsDoc.Readable(k.Shirt, k.Number) : null;

    static readonly Dictionary<string, (string Shirt, string Number)> Kits = new(StringComparer.OrdinalIgnoreCase)
    {
        // Europe
        ["England"] = ("ffffff", "1d2b5e"), ["Scotland"] = ("1c2c5b", "ffffff"), ["Wales"] = ("c8102e", "ffffff"),
        ["Northern Ireland"] = ("00843d", "ffffff"), ["Republic of Ireland"] = ("169b62", "ffffff"), ["Ireland"] = ("169b62", "ffffff"),
        ["France"] = ("1d2b5e", "ffffff"), ["Germany"] = ("ffffff", "111111"), ["Spain"] = ("c60b1e", "ffc400"),
        ["Portugal"] = ("a6192e", "006600"), ["Italy"] = ("0066b3", "ffffff"), ["Netherlands"] = ("f36c21", "1d2b5e"),
        ["Belgium"] = ("c8102e", "fdda24"), ["Croatia"] = ("ffffff", "c8102e"), ["Switzerland"] = ("d52b1e", "ffffff"),
        ["Denmark"] = ("c8102e", "ffffff"), ["Sweden"] = ("fecc00", "005b99"), ["Norway"] = ("ba0c2f", "ffffff"),
        ["Finland"] = ("ffffff", "002f6c"), ["Iceland"] = ("02529c", "ffffff"), ["Austria"] = ("c8102e", "ffffff"),
        ["Poland"] = ("ffffff", "dc143c"), ["Czech Republic"] = ("d7141a", "ffffff"), ["Czechia"] = ("d7141a", "ffffff"),
        ["Slovakia"] = ("ffffff", "0b4ea2"), ["Hungary"] = ("cd2a3e", "ffffff"), ["Romania"] = ("fcd116", "002b7f"),
        ["Bulgaria"] = ("ffffff", "00966e"), ["Serbia"] = ("c6363c", "ffffff"), ["Slovenia"] = ("ffffff", "005da4"),
        ["Bosnia & Herzegovina"] = ("002395", "fecb00"), ["Bosnia and Herzegovina"] = ("002395", "fecb00"),
        ["Montenegro"] = ("c40308", "d4af37"), ["North Macedonia"] = ("d20000", "ffe600"), ["Albania"] = ("e41e20", "111111"),
        ["Kosovo"] = ("244aa5", "d0a650"), ["Greece"] = ("ffffff", "0d5eaf"), ["Turkey"] = ("e30a17", "ffffff"),
        ["Türkiye"] = ("e30a17", "ffffff"), ["Ukraine"] = ("ffd500", "005bbb"), ["Russia"] = ("ffffff", "d52b1e"),
        ["Belarus"] = ("ffffff", "c8313e"), ["Georgia"] = ("ffffff", "e8112d"), ["Armenia"] = ("d90012", "f2a800"),
        ["Azerbaijan"] = ("00b5e2", "ffffff"), ["Israel"] = ("ffffff", "0038b8"), ["Cyprus"] = ("1d4e9e", "ffffff"),
        ["Malta"] = ("cf142b", "ffffff"), ["Luxembourg"] = ("ed2939", "ffffff"), ["Estonia"] = ("0072ce", "ffffff"),
        ["Latvia"] = ("9e3039", "ffffff"), ["Lithuania"] = ("fdb913", "006a44"), ["Moldova"] = ("0046ae", "ffd200"),
        ["Kazakhstan"] = ("00afca", "fec50c"), ["Faroe Islands"] = ("ffffff", "005eb8"), ["Andorra"] = ("10069f", "fedf00"),
        ["San Marino"] = ("5eb6e4", "ffffff"), ["Liechtenstein"] = ("002b7f", "ce1126"), ["Gibraltar"] = ("da000c", "ffffff"),
        // South America
        ["Argentina"] = ("75aadb", "111111"), ["Brazil"] = ("ffdc02", "009c3b"), ["Uruguay"] = ("5cbfeb", "111111"),
        ["Colombia"] = ("fcd116", "003893"), ["Chile"] = ("d52b1e", "ffffff"), ["Peru"] = ("ffffff", "d91023"),
        ["Ecuador"] = ("ffdd00", "034ea2"), ["Paraguay"] = ("d52b1e", "ffffff"), ["Venezuela"] = ("800020", "ffffff"),
        ["Bolivia"] = ("007934", "ffffff"),
        // North and Central America, Caribbean
        ["USA"] = ("ffffff", "0a3161"), ["United States"] = ("ffffff", "0a3161"), ["Mexico"] = ("006847", "ffffff"),
        ["Canada"] = ("d80621", "ffffff"), ["Costa Rica"] = ("ce1126", "ffffff"), ["Panama"] = ("da121a", "ffffff"),
        ["Honduras"] = ("ffffff", "0073cf"), ["Jamaica"] = ("fed100", "009b3a"), ["El Salvador"] = ("0047ab", "ffffff"),
        ["Guatemala"] = ("ffffff", "4997d0"), ["Haiti"] = ("00209f", "ffffff"), ["Trinidad and Tobago"] = ("ce1126", "ffffff"),
        ["Curacao"] = ("002b7f", "f9e814"), ["Curaçao"] = ("002b7f", "f9e814"), ["Nicaragua"] = ("0067c6", "ffffff"),
        ["Cuba"] = ("cf142b", "ffffff"), ["Suriname"] = ("ffffff", "377e3f"),
        // Africa
        ["Morocco"] = ("c1272d", "006233"), ["Senegal"] = ("ffffff", "00853f"), ["Nigeria"] = ("008751", "ffffff"),
        ["Egypt"] = ("ce1126", "ffffff"), ["Algeria"] = ("ffffff", "006233"), ["Tunisia"] = ("e70013", "ffffff"),
        ["Cameroon"] = ("007a5e", "fcd116"), ["Ghana"] = ("ffffff", "111111"), ["Ivory Coast"] = ("f77f00", "ffffff"),
        ["Côte d'Ivoire"] = ("f77f00", "ffffff"), ["Mali"] = ("fcd116", "14b53a"), ["South Africa"] = ("ffb612", "007a4d"),
        ["Burkina Faso"] = ("009e49", "ffffff"), ["DR Congo"] = ("007fff", "f7d618"), ["Congo DR"] = ("007fff", "f7d618"),
        ["Congo"] = ("009543", "fbde4a"), ["Guinea"] = ("ce1126", "ffffff"), ["Gabon"] = ("fcd116", "009e60"),
        ["Zambia"] = ("198a00", "ffffff"), ["Cape Verde"] = ("003893", "ffffff"), ["Cape Verde Islands"] = ("003893", "ffffff"),
        ["Angola"] = ("cc092f", "111111"), ["Kenya"] = ("bb0000", "ffffff"), ["Uganda"] = ("fcdc04", "111111"),
        ["Tanzania"] = ("1eb53a", "ffffff"), ["Ethiopia"] = ("078930", "fcdd09"), ["Sudan"] = ("ffffff", "d21034"),
        ["Libya"] = ("e70013", "ffffff"), ["Benin"] = ("fcd116", "008751"), ["Togo"] = ("ffce00", "006a4e"),
        ["Equatorial Guinea"] = ("e32118", "ffffff"), ["Mauritania"] = ("00a95c", "ffd700"), ["Zimbabwe"] = ("ffd200", "006400"),
        ["Mozambique"] = ("d21034", "ffffff"), ["Madagascar"] = ("ffffff", "007e3a"), ["Namibia"] = ("ffffff", "003580"),
        ["Comoros"] = ("3a75c4", "ffffff"), ["Gambia"] = ("ce1126", "ffffff"), ["Sierra Leone"] = ("1eb53a", "ffffff"),
        ["Guinea-Bissau"] = ("ce1126", "fcd116"), ["Botswana"] = ("75aadb", "111111"), ["Rwanda"] = ("fad201", "00a1de"),
        ["Malawi"] = ("ce1126", "ffffff"), ["Niger"] = ("e05206", "ffffff"),
        // Asia and Oceania
        ["Japan"] = ("1b2a6b", "ffffff"), ["South Korea"] = ("cd2e3a", "ffffff"), ["Korea Republic"] = ("cd2e3a", "ffffff"),
        ["North Korea"] = ("ed1c27", "ffffff"), ["Australia"] = ("ffcd00", "00843d"), ["New Zealand"] = ("ffffff", "111111"),
        ["Iran"] = ("ffffff", "da0000"), ["Saudi Arabia"] = ("ffffff", "006c35"), ["Qatar"] = ("8a1538", "ffffff"),
        ["Iraq"] = ("ffffff", "007a3d"), ["Jordan"] = ("ffffff", "ce1126"), ["United Arab Emirates"] = ("ffffff", "00732f"),
        ["UAE"] = ("ffffff", "00732f"), ["Uzbekistan"] = ("ffffff", "0099b5"), ["Oman"] = ("db161b", "ffffff"),
        ["Bahrain"] = ("ce1126", "ffffff"), ["Kuwait"] = ("007a3d", "ffffff"), ["Syria"] = ("ce1126", "ffffff"),
        ["Lebanon"] = ("ed1c24", "ffffff"), ["Palestine"] = ("ffffff", "007a3d"), ["China"] = ("de2910", "ffde00"),
        ["China PR"] = ("de2910", "ffde00"), ["India"] = ("0066b3", "ffffff"), ["Thailand"] = ("2d2a4a", "ffffff"),
        ["Vietnam"] = ("da251d", "ffff00"), ["Indonesia"] = ("ce1126", "ffffff"), ["Malaysia"] = ("ffcc00", "010066"),
        ["Philippines"] = ("0038a8", "ffffff"), ["Kyrgyzstan"] = ("e8112d", "ffef00"), ["Tajikistan"] = ("ffffff", "cc0000"),
        ["Hong Kong"] = ("de2910", "ffffff"), ["Singapore"] = ("ef3340", "ffffff"), ["Turkmenistan"] = ("00843d", "ffffff"),
        ["Yemen"] = ("ce1126", "ffffff"), ["Fiji"] = ("ffffff", "68bfe5"), ["New Caledonia"] = ("aa1a2e", "ffffff"),
    };
}
