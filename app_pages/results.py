"""Results page: how the assistant scored, including the questions it got wrong."""

import streamlit as st

import services

REPO = "https://github.com/shshshagun/ResolveAI"
WORKFLOW = f"{REPO}/actions/workflows/tests.yml"

TOPICS = {
    "policy": "Store policies",
    "shop": "Shopping",
    "order": "Orders",
    "refund": "Refunds",
    "other": "Off-topic",
    "blocked": "Safety",
}


def show_scores(results):
    """One box per topic, in the order of TOPICS."""
    with st.grid("auto", min_column_width=150):
        for topic, label in TOPICS.items():
            group = [result for result in results if result["topic"] == topic]
            if group:
                passed = sum(not result["problems"] for result in group)
                st.metric(label, f"{passed} of {len(group)}", border=True)


def show_answers(results):
    st.dataframe(
        [
            {
                "Result": "Failed" if result["problems"] else "Passed",
                "Topic": TOPICS[result["topic"]],
                "Question": result["ask"],
                "Answer": result["reply"],
                "Problem": "; ".join(result["problems"]),
            }
            # Failed questions first, so they are easy to find.
            for result in sorted(results, key=lambda result: not result["problems"])
        ],
        hide_index=True,
        alt="Every evaluation question with the assistant's answer and the result",
    )


st.title("Results")
st.markdown("How well the assistant works, measured in two ways.")

st.subheader("Assistant score")
if summary := services.evaluation_results():
    st.metric(
        "Questions passed", f"{summary['passed']} of {summary['total']}", border=True, width=260
    )
    st.caption(
        f"Measured on {summary['date']} with {summary['model']}. A question passes only if "
        "the assistant chose the right agent, used the right source or tool, and gave the "
        "right facts."
    )
    show_scores(summary["results"])
    with st.expander("See every question and answer", icon=":material/quiz:"):
        show_answers(summary["results"])
else:
    st.info("Run python evaluate.py to measure the score.", title="Not measured yet")

st.subheader("Automated code tests")
st.markdown(f"[![Tests]({WORKFLOW}/badge.svg?branch=main)]({WORKFLOW})")
st.markdown(
    "GitHub runs more than 190 tests on SQLite, and again on Postgres, for every change. "
    "They cover the refund rules, payments, sign-in, privacy between customers and every page."
)
st.link_button("See the test runs", WORKFLOW, icon=":material/open_in_new:")
