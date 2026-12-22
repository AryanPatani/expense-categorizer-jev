"""Tiny demo UI. Run: streamlit run app.py
Uses the same package as the API. Set CATEGORIZER_MODE=jev to call the real model."""
import pandas as pd
import streamlit as st

from expense_categorizer.categorizer import CategorizerError
from expense_categorizer.config import Settings
from expense_categorizer.factory import build_service
from expense_categorizer.preprocessing import InvalidInput


@st.cache_resource
def get_app_parts():
    settings = Settings.from_env()
    return settings, build_service(settings)


settings, service = get_app_parts()

st.title("Expense Categorizer (powered by Jev)")
if settings.categorizer_mode != "jev":
    st.warning("Fake mode: no model calls are made and results come from simple keyword rules. "
               "Set CATEGORIZER_MODE=jev (and TYPESAFE_API_KEY) to use the real model.")

tab1, tab2 = st.tabs(["Single transaction", "Upload CSV"])

with tab1:
    desc = st.text_input("Transaction description", "SWIGGY ORDER 4521")
    amount = st.number_input("Amount", min_value=0.0, value=450.0)
    if st.button("Categorize"):
        try:
            c = service.categorize(desc, amount)
        except (InvalidInput, CategorizerError) as exc:
            st.error(str(exc))
        else:
            out = c.output
            st.subheader(c.final_category)
            st.write(f"Top pick: **{out.category}** (confidence {out.confidence:.2f})")
            if c.status == "needs_review":
                st.warning(f"Confidence is below {settings.confidence_threshold}, so this is flagged for manual review.")
            st.bar_chart(pd.Series(out.probabilities))
            if out.recurring is not None:
                st.caption(f"Looks recurring: {out.recurring:.0%}")

with tab2:
    f = st.file_uploader("CSV with a 'description' column (optional 'amount')", type="csv")
    if f:
        df = pd.read_csv(f)
        if "description" not in df.columns:
            st.error("The CSV needs a 'description' column.")
        else:
            cats, confs = [], []
            for _, r in df.iterrows():
                try:
                    c = service.categorize(r["description"], r.get("amount"))
                    cats.append(c.final_category)
                    confs.append(round(c.output.confidence, 2))
                except InvalidInput as exc:
                    cats.append(f"invalid: {exc}")
                    confs.append(None)
                except CategorizerError as exc:
                    st.error(str(exc))
                    st.stop()
            df["category"], df["confidence"] = cats, confs
            st.dataframe(df)
            if "amount" in df:
                st.bar_chart(df.groupby("category")["amount"].sum())
