# # models/localvol_calibrator.py
# import QuantLib as ql
# import numpy as np
# import pandas as pd

# class LocalVolCalibrator:
#     def __init__(self, r=0.05, q=0.0):
#         self.r = r
#         self.q = q
#         self.local_vol_surface = None
#         self.black_var_surface = None

#     def build_surface(self, options_df, spot):
#         """
#         options_df: DataFrame with columns ['expiry' (datetime), 'strike', 'iv'] where iv is implied vol (decimal)
#         Build QuantLib BlackVarianceSurface and LocalVolSurface.
#         """
#         # Prepare term structure inputs
#         today = ql.Date.todaysDate()
#         day_count = ql.Actual365Fixed()
#         # unique expiries
#         expiries = sorted(options_df['expiry'].unique())
#         times = [ (exp - pd.to_datetime(exp).normalize()).days for exp in expiries ]  # not used
#         # Convert expiries to QuantLib dates & times (as year fractions)
#         ql_dates = [ ql.Date(exp.day, exp.month, exp.year) for exp in expiries ]
#         times = [ ql.Actual365Fixed().yearFraction(ql.Date.todaysDate(), d) for d in ql_dates ]

#         strikes_unique = sorted(options_df['strike'].unique())
#         # Build vol matrix (rows: expiries, cols: strikes)
#         vol_matrix = []
#         for exp in expiries:
#             row = []
#             for K in strikes_unique:
#                 iv = options_df[(options_df['expiry']==exp) & (options_df['strike']==K)]['iv']
#                 if len(iv):
#                     row.append(float(iv.iloc[0]))
#                 else:
#                     row.append(float('nan'))
#             vol_matrix.append(row)

#         # replace NaN with simple interpolation across strikes/time (very simple)
#         vol_np = np.array(vol_matrix, dtype=float)
#         # simple fill: columnwise forward/backfill
#         for j in range(vol_np.shape[1]):
#             col = vol_np[:,j]
#             mask = np.isnan(col)
#             if mask.all():
#                 vol_np[:,j] = 0.2
#             else:
#                 # fill
#                 inds = np.where(~mask)[0]
#                 for i in range(len(col)):
#                     if np.isnan(col[i]):
#                         # find nearest
#                         nearest = inds[np.argmin(np.abs(inds - i))]
#                         col[i] = col[nearest]
#                 vol_np[:,j] = col

#         # Construct QuantLib BlackVarianceSurface
#         calendar = ql.NullCalendar()
#         vol_ts = ql.BlackVarianceSurface(
#             ql.Date.todaysDate(), calendar,
#             ql_dates, strikes_unique, vol_np.tolist(), ql.Actual365Fixed()
#         )
#         self.black_var_surface = vol_ts
#         # Build local vol surface
#         spot_quote = ql.QuoteHandle(ql.SimpleQuote(spot))
#         flat_ts = ql.YieldTermStructureHandle(ql.FlatForward(ql.Date.todaysDate(), self.r, ql.Actual365Fixed()))
#         div_ts = ql.YieldTermStructureHandle(ql.FlatForward(ql.Date.todaysDate(), self.q, ql.Actual365Fixed()))
#         self.local_vol_surface = ql.LocalVolSurface(ql.Handle(vol_ts), flat_ts, div_ts, spot_quote)

#         return True

#     def local_vol_at(self, strike, expiry_dt):
#         """Return local vol at given strike & expiry (expiry as datetime.date)"""
#         if self.local_vol_surface is None:
#             return np.nan
#         ql_date = ql.Date(expiry_dt.day, expiry_dt.month, expiry_dt.year)
#         t = ql.Actual365Fixed().yearFraction(ql.Date.todaysDate(), ql_date)
#         return self.local_vol_surface.localVol(t, float(strike))

#     def model_iv_for_strikes(self, strikes, expiry_dt, spot):
#         """Return implied vols for strikes using local vol surface via BlackScholesEngine"""
#         if self.local_vol_surface is None:
#             return [np.nan]*len(strikes)
#         ql_date = ql.Date(expiry_dt.day, expiry_dt.month, expiry_dt.year)
#         t = ql.Actual365Fixed().yearFraction(ql.Date.todaysDate(), ql_date)
#         # For each strike, price using local vol model then invert to implied vol (we can approximate by returning local vol)
#         ivs = []
#         for K in strikes:
#             lv = self.local_vol_at(K, expiry_dt)
#             ivs.append(float(lv))
#         return np.array(ivs)


import QuantLib as ql
import numpy as np
import pandas as pd
import datetime

class LocalVolCalibrator:
    def __init__(self, r=0.05, q=0.0):
        self.r = r
        self.q = q
        self.local_vol_surface = None
        self.black_var_surface = None

    def build_surface(self, options_df, spot):
        """
        options_df: DataFrame with columns ['expiry' (datetime), 'strike', 'iv'] where iv is implied vol (decimal)
        Build QuantLib BlackVarianceSurface and LocalVolSurface.
        """

        # Helper function to convert any date-like input to Python datetime.date
        def as_pydate(x):
            if isinstance(x, pd.Timestamp):
                return x.date()
            elif isinstance(x, datetime.datetime):
                return x.date()
            elif isinstance(x, datetime.date):
                return x
            else:
                return pd.to_datetime(x).date()  # fallback conversion

        today = ql.Date.todaysDate()
        day_count = ql.Actual365Fixed()

        expiries = sorted(options_df['expiry'].apply(as_pydate).unique())
        # Create QuantLib dates and year fraction times for expiries
        ql_dates = [ql.Date(e.day, e.month, e.year) for e in expiries]
        times = [day_count.yearFraction(today, d) for d in ql_dates]

        strikes_unique = sorted(options_df['strike'].unique())

        vol_matrix = []
        for exp in expiries:
            row = []
            for K in strikes_unique:
                iv = options_df[
                    (options_df['expiry'].apply(as_pydate) == exp) & (options_df['strike'] == K)
                ]['iv']
                if len(iv):
                    row.append(float(iv.iloc[0]))
                else:
                    row.append(float('nan'))
            vol_matrix.append(row)

        vol_np = np.array(vol_matrix, dtype=float)

        # Simple interpolation for missing vol values column wise
        for j in range(vol_np.shape[1]):
            col = vol_np[:, j]
            mask = np.isnan(col)
            if mask.all():
                vol_np[:, j] = 0.2  # default vol if entire column missing
            else:
                inds = np.where(~mask)[0]
                for i in range(len(col)):
                    if np.isnan(col[i]):
                        nearest = inds[np.argmin(np.abs(inds - i))]
                        col[i] = col[nearest]
                vol_np[:, j] = col

        calendar = ql.NullCalendar()
        vol_ts = ql.BlackVarianceSurface(
            today, calendar,
            ql_dates, strikes_unique, vol_np.tolist(), day_count
        )
        self.black_var_surface = vol_ts

        spot_quote = ql.QuoteHandle(ql.SimpleQuote(spot))
        flat_ts = ql.YieldTermStructureHandle(ql.FlatForward(today, self.r, day_count))
        div_ts = ql.YieldTermStructureHandle(ql.FlatForward(today, self.q, day_count))

        self.local_vol_surface = ql.LocalVolSurface(ql.Handle(vol_ts), flat_ts, div_ts, spot_quote)

        return True

    def local_vol_at(self, strike, expiry_dt):
        """Return local vol at given strike & expiry (expiry as datetime.date)"""
        if self.local_vol_surface is None:
            return np.nan
        ql_date = ql.Date(expiry_dt.day, expiry_dt.month, expiry_dt.year)
        t = ql.Actual365Fixed().yearFraction(ql.Date.todaysDate(), ql_date)
        return self.local_vol_surface.localVol(t, float(strike))

    def model_iv_for_strikes(self, strikes, expiry_dt, spot):
        """Return implied vols for strikes using local vol surface via BlackScholesEngine"""
        if self.local_vol_surface is None:
            return [np.nan] * len(strikes)
        ql_date = ql.Date(expiry_dt.day, expiry_dt.month, expiry_dt.year)
        t = ql.Actual365Fixed().yearFraction(ql.Date.todaysDate(), ql_date)
        ivs = []
        for K in strikes:
            lv = self.local_vol_at(K, expiry_dt)
            ivs.append(float(lv))
        return np.array(ivs)
