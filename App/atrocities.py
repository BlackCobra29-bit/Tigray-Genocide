from math import floor, log10

from django.db.models import Count, Sum
import plotly.graph_objs as go

from .models import Atrocity, Civilian_victims, Unverified_civilian


# Public filters and both charts group older spellings under one display label.
PERPETRATOR_GROUPS = {
    item.label.replace("\xa0", " "): (item.value,) for item in Atrocity
}
PERPETRATOR_GROUPS["Killed by Amhara militia and Fano"] = (
    "Killed by Amhara militia and Fano",
    Atrocity.AMHARA_AND_FANO.value,
    "Killed by Amhara militia\xc2\xa0and\xc2\xa0Fano",
)

# Keep the existing chart order and each category's color even for sparse data.
CHART_COLORS = {
    Atrocity.FOOD: "rgb(13, 93, 149)",
    Atrocity.ERITREAN: "rgb(36, 102, 71)",
    Atrocity.MEDICINE: "#2ca02c",
    Atrocity.ETHIOPIAN: "#d62728",
    Atrocity.JOINT: "rgb(126, 34, 189)",
    Atrocity.AMHARA_AND_FANO: "rgb(121, 53, 40)",
    Atrocity.AFAR_MILITIA: "#007b83",
}


def _format_share(count, total):
    if not total:
        return "N/A"
    share = 100 * count / total
    # Keep one decimal for ordinary shares and the first significant digit for tiny ones.
    decimals = max(1, -floor(log10(share)))
    return f"{share:.{decimals}f}%"


def build_atrocity_chart(total_count):
    verified = dict(
        Civilian_victims.objects.filter(approval=True)
        .values_list("perpetrator")
        .annotate(count=Count("id"))
    )
    unverified = dict(
        Unverified_civilian.objects.values_list("perpetrator")
        .annotate(total=Sum("number_of_civilian"))
    )
    labels, values, colors, percentages = [], [], [], []
    for item, color in CHART_COLORS.items():
        label = item.label.replace("\xa0", " ")
        count = sum(
            verified.get(key, 0) + unverified.get(key, 0)
            for key in PERPETRATOR_GROUPS[label]
        )
        if count > 0:
            percentage = _format_share(count, total_count)
            labels.append(f"{label} ({percentage})")
            values.append(count)
            colors.append(color)
            percentages.append(percentage)

    return go.Figure(
        data=[go.Pie(
            labels=labels,
            values=values,
            marker=dict(colors=colors),
            hoverinfo="label+value",
            text=percentages,
            texttemplate="%{value:,}<br>%{text}",
            textposition="inside",
            textfont=dict(color="white", size=14),
        )]
    )
