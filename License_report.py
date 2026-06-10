from scripts.API.NinjaAPICalls import ninja_report
from scripts.API.DattoAPICalls import datto_report
from scripts.API.BeevoxAPICalls import beevox_report
from scripts.API.ITCloudAPICalls import itcloud_report

def license_report():

    ninja_report()
    beevox_report()
    datto_report()
    itcloud_report()

if __name__ == "__main__":

    license_report()