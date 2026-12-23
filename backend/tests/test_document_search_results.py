from app.services.tools.document_tools.read import _search_result


def test_search_prioritizes_ids_and_deduplicates_ranges_in_match_order():
    matches = [
        {"paragraphIndex": 5, "paragraphId": -2},
        {"paragraphIndex": 5, "paragraphId": -2},
        {"paragraphIndex": 1},
        {"paragraphIndex": 9, "paragraphId": 1},
    ]
    result = _search_result({"matches": matches, "matchCount": 4, "matchedParaIDs": [1, 8]}, {})
    assert result["matchedParaIndices"] == [1, 5, 9]
    assert result["matchedParaIDs"] == [-2, 1, 8]
    assert result["suggestedReadRanges"] == [
        {"startParaID": -2, "endParaID": -2},
        {"startParaIndex": 1, "endParaIndex": 1},
        {"startParaID": 1, "endParaID": 1},
    ]


def test_search_caps_suggestions_without_dropping_matches():
    matches = [{"paragraphIndex": i} for i in range(25)]
    result = _search_result({"matches": matches, "matchCount": 25}, {})
    assert len(result["suggestedReadRanges"]) == 20
    assert result["matchedParaIndices"] == list(range(25))
    assert result["matches"] == matches
