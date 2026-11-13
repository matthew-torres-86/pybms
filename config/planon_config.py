import os

import planon


def setup_planon() -> None:
    planon.PlanonResource.set_site(site=os.environ["PLANON_API_URL"])
    planon.PlanonResource.set_header(jwt=os.environ["PLANON_API_KEY"])
