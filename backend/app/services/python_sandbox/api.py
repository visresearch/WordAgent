"""Explicit capabilities for numerical work. Never hand a module to a query."""

import builtins
from importlib import import_module


def _names(words):
    return frozenset(words.split())


BUILTINS = {
    name: getattr(builtins, name)
    for name in _names(
        "abs all any bool dict divmod enumerate float int len list max min range reversed round "
        "set sorted str sum tuple zip"
    )
}

_MATH = """pi e tau inf nan sqrt exp expm1 log log1p log2 log10 fabs floor ceil trunc factorial
    comb perm gcd lcm isclose isfinite isnan isinf sin cos tan asin acos atan atan2 sinh cosh tanh
    degrees radians hypot erf erfc gamma lgamma fsum prod dist"""
_STATS = "mean median mode stdev pstdev variance pvariance quantiles correlation linear_regression"
_PLOTS = "plot scatter step stem bar barh hist pie boxplot fill fill_between imshow errorbar stackplot axhline axvline"
_ARRAY = "sum mean min max std var prod cumsum cumprod argmin argmax round all any reshape copy transpose"
MODULES = {
    "math": _names(_MATH),
    "statistics": _names(_STATS),
    "numpy": _names(
        _ARRAY
        + """ array asarray arange linspace logspace meshgrid zeros ones full
        sqrt square exp log log10 log2 abs sin cos tan arcsin arccos arctan sinh cosh tanh
        pi e nan inf isnan isfinite where select clip diff gradient concatenate stack hstack vstack
        dot matmul polyfit polyval median percentile quantile unique sort argsort corrcoef histogram
        nanmean nanstd nansum maximum minimum floor ceil radians degrees"""
    ),
    "numpy.linalg": {"norm", "solve", "inv", "det", "lstsq"},
    "pandas": _names("DataFrame Series concat date_range to_datetime to_numeric isna notna cut crosstab"),
    "matplotlib.pyplot": _names(
        _PLOTS
        + """ figure subplots subplot gca gcf close fignum_exists title xlabel
        ylabel xlim ylim xticks yticks grid legend tight_layout subplots_adjust text annotate colorbar"""
    ),
    "matplotlib.ticker": {"PercentFormatter", "MultipleLocator", "MaxNLocator"},
    "seaborn": _names(
        "lineplot scatterplot barplot histplot boxplot heatmap violinplot countplot regplot color_palette"
    ),
}

# Resolution uses the concrete receiver type. In particular there is no generic
# getattr, module traversal, file-based IO, pandas eval/query, or str.format.
_TABLE = _names("""head tail shape size columns index values describe groupby sort_values value_counts
    mean median min max sum count std var quantile corr nunique unique fillna dropna drop_duplicates
    copy to_numpy tolist to_list rename reset_index set_index round pivot pivot_table""")
_MEMBERS = {
    list: {"append", "extend", "count", "index", "reverse", "sort"},
    dict: {"get", "keys", "values", "items", "update"},
    str: {"join", "split", "splitlines", "strip", "lower", "upper", "replace", "startswith", "endswith", "count"},
    ("numpy", "ndarray"): _names(_ARRAY + " shape size ndim T tolist ravel squeeze flatten"),
    ("pandas", "DataFrame"): _TABLE,
    ("pandas", "Series"): _TABLE,
    ("pandas", "DataFrameGroupBy"): {"sum", "mean", "median", "min", "max", "count", "size"},
    ("pandas", "SeriesGroupBy"): {"sum", "mean", "median", "min", "max", "count", "size"},
    ("matplotlib", "Figure"): _names(
        "add_subplot suptitle tight_layout subplots_adjust autofmt_xdate colorbar legend number"
    ),
    ("matplotlib", "Axes"): _names(
        _PLOTS
        + """ set set_title set_xlabel set_ylabel set_xlim set_ylim set_xticks set_yticks
        set_xticklabels set_yticklabels set_xscale set_yscale set_visible set_aspect set_axis_off set_facecolor
        grid legend text annotate tick_params bar_label spines xaxis yaxis twinx"""
    ),
    ("matplotlib", "XAxis"): {"set_major_formatter", "set_major_locator"},
    ("matplotlib", "YAxis"): {"set_major_formatter", "set_major_locator"},
    ("matplotlib", "Spine"): {"set_visible", "set_color"},
    ("matplotlib", "Rectangle"): {"get_x", "get_y", "get_width", "get_height"},
}


def attribute(obj, name, *, module=False, call=False):
    if module:
        allowed = MODULES[obj]
    else:
        cls = type(obj)
        allowed = _MEMBERS.get(cls, _MEMBERS.get((cls.__module__.split(".")[0], cls.__name__), ()))
    if name not in allowed:
        raise ValueError(f"禁止访问 {name}")
    value = getattr(import_module(obj) if module else obj, name)
    if callable(value) != call:
        raise ValueError(f"不支持此用法：{name}")
    return value


def _check_options(value):
    if isinstance(value, dict):
        for key, item in value.items():
            if key in {"usetex", "text.usetex", "fname", "fontproperties", "file", "path", "out", "url", "backend"}:
                raise ValueError(f"不支持参数 {key}")
            _check_options(item)
    elif isinstance(value, (list, tuple)):
        for item in value:
            _check_options(item)


def api_call(function, args, kwargs):
    name = getattr(function, "__name__", "")
    # pandas can dispatch aggregation strings as arbitrary methods.
    if name in {"pivot_table", "crosstab"} and (
        len(args) > 3 or kwargs.get("aggfunc", "mean") not in {"sum", "mean", "size", "count", "min", "max", "median"}
    ):
        raise ValueError("不支持该聚合方法")
    if name == "set" and set(kwargs) - {"xlabel", "ylabel", "title", "xlim", "ylim", "xticks", "yticks", "aspect"}:
        raise ValueError("请使用具体的坐标轴设置方法")
    if name == "set_major_formatter" and (not args or isinstance(args[0], str)):
        raise ValueError("请使用 PercentFormatter")
    if (getattr(function, "__module__", "") or "").startswith(("matplotlib", "seaborn")):
        _check_options(kwargs)
    return function(*args, **kwargs)
