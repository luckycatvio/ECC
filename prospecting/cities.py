"""Target geography for the accounting-firm prospect pull.

Strategy: mid-size cities and suburbs only. The top-10 US metro downtowns are
deliberately excluded -- they are saturated with large regional firms that
already have modern sites, and their listings crowd out the small
owner-operator practices we actually want.
"""

# Downtown cores of the top-10 US metros. We never query these, and we also
# post-filter results whose city lands here (Google happily returns a downtown
# Dallas firm for a "Plano" query).
EXCLUDED_METRO_CORES = {
    "new york", "manhattan", "brooklyn", "bronx",
    "los angeles", "chicago",
    "dallas", "houston",
    "atlanta",
    "washington",
    "philadelphia",
    "miami",
    "phoenix",
}

# ~15 mid-size cities / suburbs per state.
TARGET_CITIES = {
    "OH": ["Akron", "Canton", "Dayton", "Toledo", "Youngstown", "Springfield",
           "Lima", "Mansfield", "Newark", "Dublin", "Westerville", "Parma",
           "Lakewood", "Beavercreek", "Strongsville"],
    "TX": ["Plano", "Arlington", "Sugar Land", "Katy", "McKinney", "Frisco",
           "Waco", "Lubbock", "Amarillo", "Tyler", "Abilene", "Midland",
           "College Station", "Round Rock", "Denton"],
    "FL": ["Cape Coral", "Sarasota", "Ocala", "Lakeland", "Port St. Lucie",
           "Palm Bay", "Naples", "Clearwater", "Gainesville", "Pensacola",
           "Tallahassee", "Brandon", "Kissimmee", "Boca Raton", "Melbourne"],
    "PA": ["Allentown", "Erie", "Reading", "Scranton", "Bethlehem", "Lancaster",
           "Harrisburg", "York", "Altoona", "State College", "Wilkes-Barre",
           "Bensalem", "Norristown", "Doylestown", "Johnstown"],
    "MI": ["Grand Rapids", "Ann Arbor", "Lansing", "Flint", "Kalamazoo",
           "Saginaw", "Troy", "Livonia", "Sterling Heights", "Warren",
           "Farmington Hills", "Novi", "Midland", "Traverse City",
           "Rochester Hills"],
    "GA": ["Augusta", "Columbus", "Macon", "Savannah", "Athens", "Marietta",
           "Roswell", "Alpharetta", "Warner Robins", "Albany", "Valdosta",
           "Gainesville", "Duluth", "Kennesaw", "Lawrenceville"],
    "NC": ["Greensboro", "Winston-Salem", "Durham", "Fayetteville", "Cary",
           "Wilmington", "High Point", "Asheville", "Concord", "Greenville",
           "Gastonia", "Rocky Mount", "Hickory", "Huntersville", "Apex"],
    "TN": ["Knoxville", "Chattanooga", "Clarksville", "Murfreesboro", "Jackson",
           "Johnson City", "Franklin", "Hendersonville", "Kingsport",
           "Cleveland", "Brentwood", "Germantown", "Collierville", "Bartlett",
           "Maryville"],
    "MO": ["Springfield", "Columbia", "Independence", "Lee's Summit",
           "St. Joseph", "St. Charles", "O'Fallon", "Joplin", "Chesterfield",
           "Cape Girardeau", "Jefferson City", "Blue Springs", "Florissant",
           "Ballwin", "Kirkwood"],
    "IN": ["Fort Wayne", "Evansville", "South Bend", "Carmel", "Fishers",
           "Bloomington", "Hammond", "Lafayette", "Muncie", "Terre Haute",
           "Noblesville", "Greenwood", "Kokomo", "Anderson", "Elkhart"],
}

QUERIES = [
    "accounting firm",
    "CPA",
    "tax accountant",
    "bookkeeping services",
]

STATES = list(TARGET_CITIES)


def is_excluded_city(city):
    """True if a result's city is a top-10 metro downtown we agreed to skip."""
    if not city:
        return False
    return city.strip().lower() in EXCLUDED_METRO_CORES


def build_query_plan(states=None, queries=None):
    """Every (query, city, state) combination we intend to ask Outscraper for.

    Returned in city-major order so that truncating the plan still leaves a
    geographically balanced pull instead of four queries deep in one city.
    """
    states = states or STATES
    queries = queries or QUERIES
    plan = []
    max_cities = max(len(TARGET_CITIES[s]) for s in states)
    for idx in range(max_cities):
        for state in states:
            city_list = TARGET_CITIES[state]
            if idx >= len(city_list):
                continue
            city = city_list[idx]
            for query in queries:
                plan.append({
                    "query": f"{query}, {city}, {state}",
                    "city": city,
                    "state": state,
                    "term": query,
                })
    return plan
