from core.db import session_scope
from core.models import PlotWatch
from engines.sat.plotwatch import check

if __name__ == "__main__":
    with session_scope() as session:
        for plot in session.query(PlotWatch).filter_by(active=True):
            print(plot.name, check(session, plot, alert=False))
