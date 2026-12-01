from .rss import RssAdapter
from .at import RisLawAdapter, RisCourtAdapter, BmfAtAdapter
from .eurlex import EurLexAdapter
from .gii import GiiAdapter
from .dip import DipAdapter
from .rii import RiiAdapter
from .amla import AmlaAdapter
from .eiopa import EiopaAdapter
from .bmf import BmfAdapter
from .curia import CuriaAdapter
from .cjeu import CjeuAdapter
from .hys import HysAdapter
from .ebaqna import EbaQnaAdapter
from .esmalib import EsmaLibAdapter
from .iosco import IoscoAdapter
from .bis import BisAdapter
from .dsnews import DsNewsAdapter
from .ecfinance import EcFinanceAdapter
from .bafinsearch import BafinSearchAdapter
from .lux import LegiluxAdapter, ChdAdapter, CssfArchiveAdapter
from .ch import (FinmaDocsAdapter, NsbAdapter, SixAdapter, OakAdapter, AmasAdapter,
                 FedlexAdapter)
from .uk import (FcaAdapter, BoeAdapter, LegislationUkAdapter, HmtAdapter, OfsiAdapter,
                 PsrAdapter, TprAdapter, FrcAdapter, IcoAdapter, UkscAdapter)

ADAPTERS = {
    "rislaw": RisLawAdapter,
    "riscourt": RisCourtAdapter,
    "bmfat": BmfAtAdapter,
    "ecfinance": EcFinanceAdapter,
    "rss": RssAdapter,
    "eurlex": EurLexAdapter,
    "gii": GiiAdapter,
    "dip": DipAdapter,
    "rii": RiiAdapter,
    "amla": AmlaAdapter,
    "eiopa": EiopaAdapter,
    "bmf": BmfAdapter,
    "curia": CuriaAdapter,
    "cjeu": CjeuAdapter,
    "hys": HysAdapter,
    "ebaqna": EbaQnaAdapter,
    "esmalib": EsmaLibAdapter,
    "iosco": IoscoAdapter,
    "bis": BisAdapter,
    "dsnews": DsNewsAdapter,
    "bafinsearch": BafinSearchAdapter,
    "legilux": LegiluxAdapter,
    "chd": ChdAdapter,
    "cssfarchive": CssfArchiveAdapter,
    "finmadocs": FinmaDocsAdapter,
    "nsb": NsbAdapter,
    "six": SixAdapter,
    "oak": OakAdapter,
    "amas": AmasAdapter,
    "fedlex": FedlexAdapter,
    "ukfca": FcaAdapter,
    "ukboe": BoeAdapter,
    "uklegislation": LegislationUkAdapter,
    "ukhmt": HmtAdapter,
    "ukofsi": OfsiAdapter,
    "ukpsr": PsrAdapter,
    "uktpr": TprAdapter,
    "ukfrc": FrcAdapter,
    "ukico": IcoAdapter,
    "uksc": UkscAdapter,
}
