# import logging
# import sqlite3
# import pandas as pd
# import numpy as np
# import datetime as dt
# import math
# from datetime import date
# import dash
# from dash import dcc, html, dash_table
# from dash.dependencies import Input, Output
# # utils & models
# from utils.option_utils import black_scholes_iv
# from models.heston_calibrator import HestonCalibrator
# from models.sabr_calibrator import SABRCalibrator
# from models.localvol_calibrator import LocalVolCalibrator
# # ---------------------------
# # Logging
# # ---------------------------
# logging.basicConfig(level=logging.DEBUG, format="%(asctime)s [%(levelname)s] %(message)s")
# # ---------------------------
# # Config
# # ---------------------------
# DB_PATH = "market_data_new.db"
# CONTRACTS_PATH = "contracts1.csv"
# PRICE_COL_CANDIDATES = ["ltp", "last_price", "close"]
# RISK_FREE_RATE = 0.05
# DIVIDEND_YIELD = 0.0
# MIN_T_DAYS = 1
# # ---------------------------
# # Load contracts (static mapping)
# # ---------------------------
# try:
#     contracts_df = pd.read_csv(CONTRACTS_PATH, dtype=str)
#     contracts_df["token"] = pd.to_numeric(contracts_df["token"], errors="coerce").astype("Int64")
#     contracts_df["strike"] = pd.to_numeric(contracts_df["strike"], errors="coerce")
#     contracts_df["expiry"] = pd.to_datetime(contracts_df["expiry"], errors="coerce").dt.date
#     contracts_df["option_type"] = contracts_df["option_type"].str.upper().str.strip()
#     contracts_df = contracts_df[["token", "expiry", "strike", "option_type", "symbol"]]
# except Exception as e:
#     logging.exception("Cannot read or process contracts file")
#     contracts_df = pd.DataFrame()
# # ---------------------------
# # Helper: read DB and merge with contracts
# # ---------------------------
# def load_market_data():
#     try:
#         conn = sqlite3.connect(DB_PATH)
#         md = pd.read_sql("SELECT * FROM market_data", conn, parse_dates=["timestamp", "exc_timestamp"])
#         conn.close()
#     except Exception as e:
#         logging.exception("Cannot open DB or read market_data")
#         return pd.DataFrame(), None
#     if md.empty:
#         return pd.DataFrame(), None
#     # normalize token
#     try:
#         if "token" not in md.columns:
#             logging.error("market_data missing 'token' column")
#             return pd.DataFrame(), None
#         md["token"] = pd.to_numeric(md["token"], errors="coerce").astype("Int64")
#     except Exception as e:
#         logging.exception("Error normalizing token column")
#         return pd.DataFrame(), None
#     # choose price column
#     price_col = None
#     for c in PRICE_COL_CANDIDATES:
#         if c in md.columns:
#             price_col = c
#             break
#     if not price_col:
#         logging.error("No valid price column found")
#         return pd.DataFrame(), None
#     # latest tick per token
#     try:
#         sort_by = "timestamp" if "timestamp" in md.columns else md.columns[0]
#         md = md.sort_values(by=[sort_by])
#         md_latest = md.groupby("token", dropna=False).last().reset_index()
#     except Exception as e:
#         logging.exception("Could not process latest tick")
#         return pd.DataFrame(), None
#     # merge with contracts
#     try:
#         df = md_latest.merge(contracts_df, on="token", how="inner")
#     except Exception as e:
#         logging.exception("Data merge error")
#         return pd.DataFrame(), None
#     if df.empty:
#         return pd.DataFrame(), None
#     try:
#         df["price"] = pd.to_numeric(df[price_col], errors="coerce")
#         df["volume"] = pd.to_numeric(df.get("volume", 0), errors="coerce").fillna(0).astype(int)
#         df["oi"] = pd.to_numeric(df.get("oi", 0), errors="coerce").fillna(0).astype(int)
#         df_opts = df[["token", "symbol", "expiry", "strike", "option_type", "price", "volume", "oi", "timestamp"]].copy()
#         # detect spot price (from futures/index if available)
#         spot_candidates = df_opts[(df_opts["strike"].isna()) & (df_opts["option_type"].isna())]
#         spot_price = None
#         if not spot_candidates.empty:
#             spot_price = float(spot_candidates["price"].iloc[-1])
#         else:
#             # fallback: pick price in index range
#             cand = df_opts[(df_opts["price"] >= 15000) & (df_opts["price"] <= 35000)]
#             if not cand.empty:
#                 spot_price = float(cand.sort_values("volume", ascending=False)["price"].iloc[0])
#         return df_opts, spot_price
#     except Exception as e:
#         logging.exception("Error processing options dataframe")
#         return pd.DataFrame(), None
# # ---------------------------
# # Dash app layout
# # ---------------------------
# app = dash.Dash(__name__)
# app.title = "Live NIFTY Options IV Dashboard"
# app.layout = html.Div([
#     html.H2("Live NIFTY IV Smile Viewer", style={"textAlign": "center"}),
#     html.Div([
#         html.Div([
#             html.Label("Expiry:"),
#             dcc.Dropdown(id="expiry-dropdown", placeholder="Select expiry")
#         ], style={"width": "30%", "display": "inline-block", "verticalAlign": "top"}),
#         html.Div([
#             html.Label("Model:"),
#             dcc.Dropdown(
#                 id="model-dropdown",
#                 options=[
#                     {"label": "Black–Scholes (market IV)", "value": "BSM"},
#                     {"label": "SABR (calibrated to market IV)", "value": "SABR"},
#                     {"label": "Heston (calibrated price → IV)", "value": "Heston"},
#                     {"label": "Local Vol (from market IV surface)", "value": "LocalVol"},
#                 ],
#                 value="BSM",
#                 clearable=False
#             )
#         ], style={"width": "30%", "display": "inline-block", "marginLeft": "20px"})
#     ], style={"marginBottom": "12px"}),
#     dcc.Interval(id="interval-component", interval=15 * 1000, n_intervals=0),
#     dcc.Graph(id="iv-smile-chart", style={"height": "520px"}),
#     html.H4("Option Chain (selected expiry)"),
#     dash_table.DataTable(
#         id="iv-table",
#         columns=[
#             {"name": "Strike", "id": "strike"},
#             {"name": "Call Price", "id": "call_price"},
#             {"name": "Call IV (market)", "id": "call_iv_market"},
#             {"name": "Call IV (model)", "id": "call_iv_model"},
#             {"name": "Put Price", "id": "put_price"},
#             {"name": "Put IV (market)", "id": "put_iv_market"},
#             {"name": "Put IV (model)", "id": "put_iv_model"},
#             {"name": "Volume", "id": "volume"},
#         ],
#         page_size=25,
#         style_cell={"textAlign": "center"},
#         style_table={"overflowX": "auto"},
#     ),
#     html.Div(id="status", style={"marginTop": "8px", "color": "#444"})
# ])
# # ---------------------------
# # Expiry dropdown
# # ---------------------------
# @app.callback(
#     Output("expiry-dropdown", "options"),
#     Output("expiry-dropdown", "value"),
#     Input("interval-component", "n_intervals")
# )
# def update_expiries(_n):
#     try:
#         df_opts, _ = load_market_data()
#         if df_opts.empty:
#             return [], None
#         exps = sorted(df_opts["expiry"].dropna().unique())
#         options = [{"label": e.strftime("%d-%b-%Y"), "value": e.strftime("%Y-%m-%d")} for e in exps]
#         value = options[0]["value"] if options else None
#         return options, value
#     except Exception as e:
#         logging.exception("update_expiries failed")
#         return [], None
# # ---------------------------
# # Main update: chart + table
# # ---------------------------
# @app.callback(
#     Output("iv-smile-chart", "figure"),
#     Output("iv-table", "data"),
#     Output("status", "children"),
#     Input("expiry-dropdown", "value"),
#     Input("model-dropdown", "value"),
#     Input("interval-component", "n_intervals"),
# )
# def update_iv(selected_expiry_iso, model_name, _n):
#     try:
#         df_opts, spot = load_market_data()
#         if df_opts.empty:
#             return {"data": [], "layout": {"title": "No market data"}}, [], "No market data in DB"
#         if selected_expiry_iso is None:
#             return {"data": [], "layout": {"title": "Select an expiry"}}, [], "No expiry selected"
#         selected_expiry = pd.to_datetime(selected_expiry_iso).date()
#         df = df_opts[df_opts["expiry"] == selected_expiry].copy()
#         if df.empty:
#             return {"data": [], "layout": {"title": f"No data for {selected_expiry_iso}"}}, [], f"No data for {selected_expiry_iso}"
#         pivot = df.pivot_table(index="strike", columns="option_type", values="price", aggfunc="last")
#         strikes = sorted([int(s) for s in pivot.index.tolist()])
#         today = dt.date.today()
#         days_to_exp = max((selected_expiry - today).days, MIN_T_DAYS)
#         T = days_to_exp / 365.0
#         call_iv_market, put_iv_market = {}, {}
#         call_price_map, put_price_map, vol_map = {}, {}, {}
#         for K in strikes:
#             try:
#                 call_price = float(pivot.loc[K]["CE"]) if ("CE" in pivot.columns and not pd.isna(pivot.loc[K]["CE"])) else np.nan
#             except Exception:
#                 call_price = np.nan
#             try:
#                 put_price = float(pivot.loc[K]["PE"]) if ("PE" in pivot.columns and not pd.isna(pivot.loc[K]["PE"])) else np.nan
#             except Exception:
#                 put_price = np.nan
#             call_price_map[K], put_price_map[K] = call_price, put_price
#             ivc, ivp = np.nan, np.nan
#             if spot and not math.isnan(spot):
#                 if not pd.isna(call_price) and call_price > 0:
#                     try:
#                         ivc = black_scholes_iv(spot, K, T, call_price, r=RISK_FREE_RATE, q=DIVIDEND_YIELD, option_type="call")
#                     except Exception as e:
#                         ivc = np.nan
#                 if not pd.isna(put_price) and put_price > 0:
#                     try:
#                         ivp = black_scholes_iv(spot, K, T, put_price, r=RISK_FREE_RATE, q=DIVIDEND_YIELD, option_type="put")
#                     except Exception as e:
#                         ivp = np.nan
#             call_iv_market[K], put_iv_market[K] = ivc, ivp
#             try:
#                 vol_ce = int(df[(df["strike"]==K) & (df["option_type"]=="CE")]["volume"].sum())
#             except Exception:
#                 vol_ce = 0
#             try:
#                 vol_pe = int(df[(df["strike"]==K) & (df["option_type"]=="PE")]["volume"].sum())
#             except Exception:
#                 vol_pe = 0
#             vol_map[K] = vol_ce + vol_pe
#         # Model calibration (same as before)
#         model_call_iv = call_iv_market.copy()
#         model_put_iv = put_iv_market.copy()
#         if model_name == "SABR":
#             iv_rows = [(K, float(np.nanmean([v for v in (call_iv_market[K], put_iv_market[K]) if not pd.isna(v)])))
#                        for K in strikes if not pd.isna(call_iv_market[K]) or not pd.isna(put_iv_market[K])]
#             if len(iv_rows) >= 3:
#                 market_iv_df = pd.DataFrame(iv_rows, columns=["strike", "iv"])
#                 sabr = SABRCalibrator(beta=0.5)
#                 forward = spot * math.exp((RISK_FREE_RATE - DIVIDEND_YIELD) * T) if spot else None
#                 try:
#                     sabr.calibrate(market_iv_df, forward)
#                     model_iv_array = sabr.model_iv(strikes, forward, T)
#                     for i, K in enumerate(strikes):
#                         model_call_iv[K] = model_put_iv[K] = float(model_iv_array[i])
#                 except Exception as e:
#                     logging.warning("SABR calibration failed: %s", e)
#         elif model_name == "Heston":
#             call_rows = df[df["option_type"]=="CE"].copy()
#             if not call_rows.empty:
#                 cal_df = call_rows.rename(columns={"price":"close"}).copy()
#                 cal_df["date"] = pd.Timestamp.now()
#                 try:
#                     hc = HestonCalibrator()
#                     res = hc.calibrate(cal_df[["expiry","date","strike","close"]], spot)
#                     params = res.get(list(res.keys())[0]) if isinstance(res, dict) and res else (2.0,0.05,0.2,-0.5,0.04)
#                     for K in strikes:
#                         try:
#                             price_call_model = hc.heston_price(spot, K, T, *params)
#                             price_put_model = hc.heston_price(spot, K, T, *params)
#                             model_call_iv[K] = black_scholes_iv(spot, K, T, price_call_model, r=RISK_FREE_RATE, q=DIVIDEND_YIELD, option_type="call")
#                             model_put_iv[K] = black_scholes_iv(spot, K, T, price_put_model, r=RISK_FREE_RATE, q=DIVIDEND_YIELD, option_type="put")
#                         except Exception:
#                             pass
#                 except Exception as e:
#                     logging.warning("Heston calibration failed: %s", e)
#         elif model_name == "LocalVol":
#             iv_rows = [{"expiry": selected_expiry, "strike": K, "iv": float(np.nanmean([v for v in (call_iv_market[K], put_iv_market[K]) if not pd.isna(v)]))}
#                        for K in strikes if not (pd.isna(call_iv_market[K]) and pd.isna(put_iv_market[K]))]
#             if len(iv_rows) >= 3:
#                 try:
#                     lv = LocalVolCalibrator(r=RISK_FREE_RATE, q=DIVIDEND_YIELD)
#                     df_lv = pd.DataFrame(iv_rows)
#                     lv.build_surface(df_lv, spot)
#                     model_iv_arr = lv.model_iv_for_strikes(strikes, selected_expiry, spot)
#                     for i, K in enumerate(strikes):
#                         model_call_iv[K] = model_put_iv[K] = float(model_iv_arr[i])
#                 except Exception as e:
#                     logging.exception("LocalVol build error: %s", e)
#         # Build table
#         table = [{
#             "strike": int(K),
#             "call_price": None if pd.isna(call_price_map[K]) else round(call_price_map[K],2),
#             "call_iv_market": None if pd.isna(call_iv_market[K]) else round(call_iv_market[K],4),
#             "call_iv_model": None if pd.isna(model_call_iv[K]) else round(model_call_iv[K],4),
#             "put_price": None if pd.isna(put_price_map[K]) else round(put_price_map[K],2),
#             "put_iv_market": None if pd.isna(put_iv_market[K]) else round(put_iv_market[K],4),
#             "put_iv_model": None if pd.isna(model_put_iv[K]) else round(model_put_iv[K],4),
#             "volume": int(vol_map.get(K,0))
#         } for K in strikes]
#         fig = {
#             "data": [
#                 {"x": [r["strike"] for r in table], "y": [r["call_iv_model"] for r in table], "type": "scatter", "mode":"lines+markers", "name":"Call (model)", "line": {"color":"blue"}},
#                 {"x": [r["strike"] for r in table], "y": [r["put_iv_model"] for r in table], "type": "scatter", "mode":"lines+markers", "name":"Put (model)", "line": {"color":"green"}},
#                 {"x": [r["strike"] for r in table], "y": [r["call_iv_market"] for r in table], "type":"scatter", "mode":"markers", "name":"Call (market)", "marker":{"color":"blue","symbol":"circle-open"}},
#                 {"x": [r["strike"] for r in table], "y": [r["put_iv_market"] for r in table], "type":"scatter", "mode":"markers", "name":"Put (market)", "marker":{"color":"green","symbol":"square-open"}}
#             ],
#             "layout": {
#                 "title": f"IV Smile ({model_name}) — Expiry {selected_expiry.strftime('%d-%b-%Y')} | Spot: {spot if spot else 'N/A'}",
#                 "xaxis": {"title":"Strike"},
#                 "yaxis": {"title":"Implied Vol"},
#                 "hovermode": "closest",
#                 "template": "plotly_white",
#                 "height": 520
#             }
#         }
#         status = f"{len(table)} strikes | Spot: {spot if spot else 'N/A'} | DTE: {days_to_exp} days"
#         return fig, table, status
#     except Exception as e:
#         logging.exception("update_iv failed")
#         return {"data": [], "layout": {"title": "Error"}}, [], f"Error: {str(e)}"
# # ---------------------------
# # Run
# # ---------------------------
# if __name__ == "__main__":
#     logging.info("Starting IV dashboard on http://0.0.0.0:8051")
#     app.run(host="0.0.0.0", port=8051, debug=True)


import logging
import sqlite3
import pandas as pd
import numpy as np
import datetime as dt
import math
from datetime import date
import dash
from dash import dcc, html, dash_table
from dash.dependencies import Input, Output
# utils & models
from utils.option_utils import black_scholes_iv
from models.heston_calibrator import HestonCalibrator
from models.sabr_calibrator import SABRCalibrator
from models.localvol_calibrator import LocalVolCalibrator

# ---------------------------
# Logging
# ---------------------------
logging.basicConfig(level=logging.DEBUG, format="%(asctime)s [%(levelname)s] %(message)s")

# ---------------------------
# Config
# ---------------------------
DB_PATH = "market_data_new.db"
CONTRACTS_PATH = "contracts1.csv"
PRICE_COL_CANDIDATES = ["ltp", "last_price", "close"]
RISK_FREE_RATE = 0.05
DIVIDEND_YIELD = 0.0
MIN_T_DAYS = 1

# ---------------------------
# Load contracts (static mapping)
# ---------------------------
try:
    contracts_df = pd.read_csv(CONTRACTS_PATH, dtype=str)
    contracts_df["token"] = pd.to_numeric(contracts_df["token"], errors="coerce").astype("Int64")
    contracts_df["strike"] = pd.to_numeric(contracts_df["strike"], errors="coerce")
    contracts_df["expiry"] = pd.to_datetime(contracts_df["expiry"], errors="coerce").dt.date
    contracts_df["option_type"] = contracts_df["option_type"].str.upper().str.strip()
    contracts_df = contracts_df[["token", "expiry", "strike", "option_type", "symbol"]]
except Exception as e:
    logging.exception("Cannot read or process contracts file")
    contracts_df = pd.DataFrame()

# ---------------------------
# Helper: read DB and merge with contracts
# ---------------------------
def load_market_data():
    try:
        conn = sqlite3.connect(DB_PATH)
        md = pd.read_sql("SELECT * FROM market_data", conn, parse_dates=["timestamp", "exc_timestamp"])
        conn.close()
    except Exception as e:
        logging.exception("Cannot open DB or read market_data")
        return pd.DataFrame(), None
    if md.empty:
        return pd.DataFrame(), None
    # normalize token
    try:
        if "token" not in md.columns:
            logging.error("market_data missing 'token' column")
            return pd.DataFrame(), None
        md["token"] = pd.to_numeric(md["token"], errors="coerce").astype("Int64")
    except Exception as e:
        logging.exception("Error normalizing token column")
        return pd.DataFrame(), None
    # choose price column
    price_col = None
    for c in PRICE_COL_CANDIDATES:
        if c in md.columns:
            price_col = c
            break
    if not price_col:
        logging.error("No valid price column found")
        return pd.DataFrame(), None
    # latest tick per token
    try:
        sort_by = "timestamp" if "timestamp" in md.columns else md.columns[0]
        md = md.sort_values(by=[sort_by])
        md_latest = md.groupby("token", dropna=False).last().reset_index()
    except Exception as e:
        logging.exception("Could not process latest tick")
        return pd.DataFrame(), None
    # merge with contracts
    try:
        df = md_latest.merge(contracts_df, on="token", how="inner")
    except Exception as e:
        logging.exception("Data merge error")
        return pd.DataFrame(), None
    if df.empty:
        return pd.DataFrame(), None
    try:
        df["price"] = pd.to_numeric(df[price_col], errors="coerce")
        df["volume"] = pd.to_numeric(df.get("volume", 0), errors="coerce").fillna(0).astype(int)
        df["oi"] = pd.to_numeric(df.get("oi", 0), errors="coerce").fillna(0).astype(int)
        df_opts = df[["token", "symbol", "expiry", "strike", "option_type", "price", "volume", "oi", "timestamp"]].copy()
        # detect spot price (from futures/index if available)
        spot_candidates = df_opts[(df_opts["strike"].isna()) & (df_opts["option_type"].isna())]
        spot_price = None
        if not spot_candidates.empty:
            spot_price = float(spot_candidates["price"].iloc[-1])
        else:
            # fallback: pick price in index range
            cand = df_opts[(df_opts["price"] >= 15000) & (df_opts["price"] <= 35000)]
            if not cand.empty:
                spot_price = float(cand.sort_values("volume", ascending=False)["price"].iloc[0])
        return df_opts, spot_price
    except Exception as e:
        logging.exception("Error processing options dataframe")
        return pd.DataFrame(), None

# ---------------------------
# Synthetic spot calculation & ATM strike selection
# ---------------------------
def calculate_synthetic_spot_and_atm(df_opts, selected_expiry):
    df_expiry = df_opts[df_opts["expiry"] == selected_expiry].copy()
    if df_expiry.empty:
        return None, None

    pivot = df_expiry.pivot_table(index="strike", columns="option_type", values="price", aggfunc="last")
    if pivot.empty:
        return None, None

    synthetic_spots = []
    for strike in pivot.index:
        call_price = pivot.at[strike, "CE"] if "CE" in pivot.columns and not pd.isna(pivot.at[strike, "CE"]) else None
        put_price = pivot.at[strike, "PE"] if "PE" in pivot.columns and not pd.isna(pivot.at[strike, "PE"]) else None
        if call_price is None or put_price is None:
            continue
        synthetic_spot = call_price - put_price + strike
        price_diff = abs(call_price - put_price)
        synthetic_spots.append((strike, synthetic_spot, price_diff))

    if not synthetic_spots:
        return None, None

    best = min(synthetic_spots, key=lambda x: x[2])  # minimize price diff
    atm_strike = best[0]
    synthetic_spot = best[1]
    return synthetic_spot, atm_strike

# ---------------------------
# Dash app layout
# ---------------------------
app = dash.Dash(__name__)
app.title = "Live NIFTY Options IV Dashboard"
app.layout = html.Div([
    html.H2("Live NIFTY IV Smile Viewer", style={"textAlign": "center"}),
    html.Div([
        html.Div([
            html.Label("Expiry:"),
            dcc.Dropdown(id="expiry-dropdown", placeholder="Select expiry")
        ], style={"width": "30%", "display": "inline-block", "verticalAlign": "top"}),
        html.Div([
            html.Label("Model:"),
            dcc.Dropdown(
                id="model-dropdown",
                options=[
                    {"label": "Black–Scholes (market IV)", "value": "BSM"},
                    {"label": "SABR (calibrated to market IV)", "value": "SABR"},
                    {"label": "Heston (calibrated price → IV)", "value": "Heston"},
                    {"label": "Local Vol (from market IV surface)", "value": "LocalVol"},
                ],
                value="BSM",
                clearable=False
            )
        ], style={"width": "30%", "display": "inline-block", "marginLeft": "20px"})
    ], style={"marginBottom": "12px"}),
    dcc.Interval(id="interval-component", interval=15 * 1000, n_intervals=0),
    dcc.Graph(id="iv-smile-chart", style={"height": "520px"}),
    html.H4("Option Chain (selected expiry)"),
    dash_table.DataTable(
        id="iv-table",
        columns=[
            {"name": "Strike", "id": "strike"},
            {"name": "Call Price", "id": "call_price"},
            {"name": "Call IV (market)", "id": "call_iv_market"},
            {"name": "Call IV (model)", "id": "call_iv_model"},
            {"name": "Put Price", "id": "put_price"},
            {"name": "Put IV (market)", "id": "put_iv_market"},
            {"name": "Put IV (model)", "id": "put_iv_model"},
            {"name": "Volume", "id": "volume"},
        ],
        page_size=25,
        style_cell={"textAlign": "center"},
        style_table={"overflowX": "auto"},
    ),
    html.Div(id="status", style={"marginTop": "8px", "color": "#444"})
])

# ---------------------------
# Expiry dropdown update
# ---------------------------
@app.callback(
    Output("expiry-dropdown", "options"),
    Output("expiry-dropdown", "value"),
    Input("interval-component", "n_intervals")
)
def update_expiries(_n):
    try:
        df_opts, _ = load_market_data()
        if df_opts.empty:
            return [], None
        exps = sorted(df_opts["expiry"].dropna().unique())
        options = [{"label": e.strftime("%d-%b-%Y"), "value": e.strftime("%Y-%m-%d")} for e in exps]
        value = options[0]["value"] if options else None
        return options, value
    except Exception as e:
        logging.exception("update_expiries failed")
        return [], None

# ---------------------------
# Main IV update
# ---------------------------
@app.callback(
    Output("iv-smile-chart", "figure"),
    Output("iv-table", "data"),
    Output("status", "children"),
    Input("expiry-dropdown", "value"),
    Input("model-dropdown", "value"),
    Input("interval-component", "n_intervals"),
)
def update_iv(selected_expiry_iso, model_name, _n):
    try:
        df_opts, spot = load_market_data()
        if df_opts.empty:
            return {"data": [], "layout": {"title": "No market data"}}, [], "No market data in DB"
        if selected_expiry_iso is None:
            return {"data": [], "layout": {"title": "Select an expiry"}}, [], "No expiry selected"
        selected_expiry = pd.to_datetime(selected_expiry_iso).date()
        df = df_opts[df_opts["expiry"] == selected_expiry].copy()
        if df.empty:
            return {"data": [], "layout": {"title": f"No data for {selected_expiry_iso}"}}, [], f"No data for {selected_expiry_iso}"

        # If spot missing or NaN, compute synthetic spot and ATM
        if spot is None or math.isnan(spot):
            synthetic_spot, atm_strike = calculate_synthetic_spot_and_atm(df_opts, selected_expiry)
            if synthetic_spot:
                spot = synthetic_spot
            else:
                spot = None

        pivot = df.pivot_table(index="strike", columns="option_type", values="price", aggfunc="last")
        strikes = sorted([int(s) for s in pivot.index.tolist()])
        today = dt.date.today()
        days_to_exp = max((selected_expiry - today).days, MIN_T_DAYS)
        T = days_to_exp / 365.0

        call_iv_market, put_iv_market = {}, {}
        call_price_map, put_price_map, vol_map = {}, {}, {}
        for K in strikes:
            try:
                call_price = float(pivot.loc[K]["CE"]) if ("CE" in pivot.columns and not pd.isna(pivot.loc[K]["CE"])) else np.nan
            except Exception:
                call_price = np.nan
            try:
                put_price = float(pivot.loc[K]["PE"]) if ("PE" in pivot.columns and not pd.isna(pivot.loc[K]["PE"])) else np.nan
            except Exception:
                put_price = np.nan
            call_price_map[K], put_price_map[K] = call_price, put_price

            ivc, ivp = np.nan, np.nan
            if spot and not math.isnan(spot):
                if not pd.isna(call_price) and call_price > 0:
                    try:
                        ivc = black_scholes_iv(spot, K, T, call_price, r=RISK_FREE_RATE, q=DIVIDEND_YIELD, option_type="call")
                    except Exception:
                        ivc = np.nan
                if not pd.isna(put_price) and put_price > 0:
                    try:
                        ivp = black_scholes_iv(spot, K, T, put_price, r=RISK_FREE_RATE, q=DIVIDEND_YIELD, option_type="put")
                    except Exception:
                        ivp = np.nan
            call_iv_market[K], put_iv_market[K] = ivc, ivp
            try:
                vol_ce = int(df[(df["strike"]==K) & (df["option_type"]=="CE")]["volume"].sum())
            except Exception:
                vol_ce = 0
            try:
                vol_pe = int(df[(df["strike"]==K) & (df["option_type"]=="PE")]["volume"].sum())
            except Exception:
                vol_pe = 0
            vol_map[K] = vol_ce + vol_pe

        # Model calibration
        model_call_iv = call_iv_market.copy()
        model_put_iv = put_iv_market.copy()
        if model_name == "SABR":
            iv_rows = [(K, float(np.nanmean([v for v in (call_iv_market[K], put_iv_market[K]) if not pd.isna(v)])))
                      for K in strikes if not pd.isna(call_iv_market[K]) or not pd.isna(put_iv_market[K])]
            if len(iv_rows) >= 3:
                market_iv_df = pd.DataFrame(iv_rows, columns=["strike", "iv"])
                sabr = SABRCalibrator(beta=0.5)
                forward = spot * math.exp((RISK_FREE_RATE - DIVIDEND_YIELD) * T) if spot else None
                try:
                    sabr.calibrate(market_iv_df, forward)
                    model_iv_array = sabr.model_iv(strikes, forward, T)
                    for i, K in enumerate(strikes):
                        model_call_iv[K] = model_put_iv[K] = float(model_iv_array[i])
                except Exception as e:
                    logging.warning("SABR calibration failed: %s", e)
        elif model_name == "Heston":
            call_rows = df[df["option_type"]=="CE"].copy()
            if not call_rows.empty:
                cal_df = call_rows.rename(columns={"price":"close"}).copy()
                cal_df["date"] = pd.Timestamp.now()
                try:
                    hc = HestonCalibrator()
                    res = hc.calibrate(cal_df[["expiry","date","strike","close"]], spot)
                    params = res.get(list(res.keys())[0]) if isinstance(res, dict) and res else (2.0,0.05,0.2,-0.5,0.04)
                    for K in strikes:
                        try:
                            price_call_model = hc.heston_price(spot, K, T, *params)
                            price_put_model = hc.heston_price(spot, K, T, *params)
                            model_call_iv[K] = black_scholes_iv(spot, K, T, price_call_model, r=RISK_FREE_RATE, q=DIVIDEND_YIELD, option_type="call")
                            model_put_iv[K] = black_scholes_iv(spot, K, T, price_put_model, r=RISK_FREE_RATE, q=DIVIDEND_YIELD, option_type="put")
                        except Exception:
                            pass
                except Exception as e:
                    logging.warning("Heston calibration failed: %s", e)
        elif model_name == "LocalVol":
            iv_rows = [{"expiry": selected_expiry, "strike": K, "iv": float(np.nanmean([v for v in (call_iv_market[K], put_iv_market[K]) if not pd.isna(v)]))}
                        for K in strikes if not (pd.isna(call_iv_market[K]) and pd.isna(put_iv_market[K]))]
            if len(iv_rows) >= 3:
                try:
                    lv = LocalVolCalibrator(r=RISK_FREE_RATE, q=DIVIDEND_YIELD)
                    df_lv = pd.DataFrame(iv_rows)
                    lv.build_surface(df_lv, spot)
                    model_iv_arr = lv.model_iv_for_strikes(strikes, selected_expiry, spot)
                    for i, K in enumerate(strikes):
                        model_call_iv[K] = model_put_iv[K] = float(model_iv_arr[i])
                except Exception as e:
                    logging.exception("LocalVol build error: %s", e)

        # Build table for display
        table = [{
            "strike": int(K),
            "call_price": None if pd.isna(call_price_map[K]) else round(call_price_map[K], 2),
            "call_iv_market": None if pd.isna(call_iv_market[K]) else round(call_iv_market[K],4),
            "call_iv_model": None if pd.isna(model_call_iv[K]) else round(model_call_iv[K],4),
            "put_price": None if pd.isna(put_price_map[K]) else round(put_price_map[K],2),
            "put_iv_market": None if pd.isna(put_iv_market[K]) else round(put_iv_market[K],4),
            "put_iv_model": None if pd.isna(model_put_iv[K]) else round(model_put_iv[K],4),
            "volume": int(vol_map.get(K, 0))
        } for K in strikes]

        fig = {
            "data": [
                {"x": [r["strike"] for r in table], "y": [r["call_iv_model"] for r in table], "type": "scatter", "mode":"lines+markers", "name":"Call (model)", "line": {"color":"blue"}},
                {"x": [r["strike"] for r in table], "y": [r["put_iv_model"] for r in table], "type": "scatter", "mode":"lines+markers", "name":"Put (model)", "line": {"color":"green"}},
                {"x": [r["strike"] for r in table], "y": [r["call_iv_market"] for r in table], "type":"scatter", "mode":"markers", "name":"Call (market)", "marker":{"color":"blue","symbol":"circle-open"}},
                {"x": [r["strike"] for r in table], "y": [r["put_iv_market"] for r in table], "type":"scatter", "mode":"markers", "name":"Put (market)", "marker":{"color":"green","symbol":"square-open"}}
            ],
            "layout": {
                "title": f"IV Smile ({model_name}) — Expiry {selected_expiry.strftime('%d-%b-%Y')} | Spot: {spot if spot else 'N/A'}",
                "xaxis": {"title":"Strike"},
                "yaxis": {"title":"Implied Vol"},
                "hovermode": "closest",
                "template": "plotly_white",
                "height": 520
            }
        }
        status = f"{len(table)} strikes | Spot: {spot if spot else 'N/A'} | DTE: {days_to_exp} days"
        return fig, table, status
    except Exception as e:
        logging.exception("update_iv failed")
        return {"data": [], "layout": {"title": "Error"}}, [], f"Error: {str(e)}"

# ---------------------------
# Run
# ---------------------------
if __name__ == "__main__":
    logging.info("Starting IV dashboard on http://0.0.0.0:8051")
    app.run(host="0.0.0.0", port=8051, debug=True)
