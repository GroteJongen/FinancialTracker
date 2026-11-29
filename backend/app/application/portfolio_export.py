# ruff: noqa: E501

"""Create a minimal XLSX portfolio report with an embedded Excel history chart."""

from datetime import date
from decimal import Decimal, InvalidOperation
from html import escape
from io import BytesIO
from zipfile import ZIP_DEFLATED, ZipFile


def _col(index):
    value = ""
    while index:
        index, rest = divmod(index - 1, 26)
        value = chr(65 + rest) + value
    return value


def _text(value):
    return escape(str(value), {'"': "&quot;", "'": "&apos;"})


def _number(value):
    if value is None:
        return None
    try:
        result = Decimal(str(value))
        return result if result.is_finite() else None
    except (InvalidOperation, ValueError):
        return None


def _cell(ref, value, style=0):
    style_attr = f' s="{style}"' if style else ""
    if value is None:
        return f'<c r="{ref}"{style_attr}/>'
    if isinstance(value, Decimal):
        return f'<c r="{ref}"{style_attr}><v>{format(value, "f")}</v></c>'
    if isinstance(value, int):
        return f'<c r="{ref}"{style_attr}><v>{value}</v></c>'
    return f'<c r="{ref}" t="inlineStr"{style_attr}><is><t xml:space="preserve">{_text(value)}</t></is></c>'


def _positions(portfolio):
    headers = [
        "Liczba jednostek",
        "Nazwa / ticker",
        "Średnia cena zakupu",
        "Waluta",
        "Łączna wartość (PLN)",
        "Zysk / strata (PLN)",
        "Rachunek",
    ]
    rows = [
        '<row r="1">' + _cell("A1", "Zestawienie portfela", 1) + "</row>",
        '<row r="2">' + _cell("A2", "Stan na: " + portfolio.get("as_of", "")) + "</row>",
        '<row r="3">'
        + "".join(_cell(_col(i) + "3", text, 2) for i, text in enumerate(headers, 1))
        + "</row>",
    ]
    for rownum, item in enumerate(portfolio.get("positions", []), 4):
        ppk = item.get("asset_class") == "PPK"
        label, ticker = str(item.get("label") or ""), item.get("symbol")
        if ticker and ticker != label:
            label = f"{label} ({ticker})" if label else ticker
        values = [
            None if ppk else _number(item.get("quantity")),
            label,
            None if ppk else _number(item.get("average_cost")),
            item.get("currency"),
            _number(item.get("value_pln")),
            _number(item.get("gain_pln")),
            item.get("account_name"),
        ]
        styles = [4, 0, 5, 0, 3, 3, 0]
        rows.append(
            f'<row r="{rownum}">'
            + "".join(
                _cell(_col(i) + str(rownum), value, styles[i - 1])
                for i, value in enumerate(values, 1)
            )
            + "</row>"
        )
    last = max(3, len(portfolio.get("positions", [])) + 3)
    widths = (
        '<cols><col min="1" max="1" width="19" customWidth="1"/>'
        '<col min="2" max="2" width="34" customWidth="1"/>'
        '<col min="3" max="3" width="23" customWidth="1"/>'
        '<col min="4" max="4" width="12" customWidth="1"/>'
        '<col min="5" max="6" width="23" customWidth="1"/>'
        '<col min="7" max="7" width="25" customWidth="1"/></cols>'
    )
    return (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        '<sheetViews><sheetView workbookViewId="0" showGridLines="0">'
        '<pane ySplit="3" topLeftCell="A4" activePane="bottomLeft" state="frozen"/>'
        "</sheetView></sheetViews>"
        + widths
        + "<sheetData>"
        + "".join(rows)
        + '</sheetData><autoFilter ref="A3:G'
        + str(last)
        + '"/></worksheet>'
    )


def _history(history):
    points = history.get("points", [])
    capital_name = "Koszt zakupów" if history.get("capital_basis") == "cost" else "Wpłaty"
    value_name = "Wartość aktywów po podatku" if history.get("tax_enabled") else "Wartość aktywów"
    rows = [
        '<row r="1">' + _cell("A1", "Historia portfela", 1) + "</row>",
        '<row r="2">'
        + _cell("A2", "PLN · podatek: " + ("tak" if history.get("tax_enabled") else "nie"))
        + "</row>",
        '<row r="3">'
        + _cell("A3", "Data", 2)
        + _cell("B3", capital_name, 2)
        + _cell("C3", value_name, 2)
        + "</row>",
    ]
    dates, capitals, values = [], [], []
    for index, point in enumerate(points):
        rownum = 4 + index
        serial = (date.fromisoformat(point["date"]) - date(1899, 12, 30)).days
        capital = point.get("capital")
        if capital is None:
            capital = point.get("contributions")
        dates.append(serial)
        capitals.append(_number(capital))
        values.append(_number(point.get("value")))
        rows.append(
            f'<row r="{rownum}">'
            + _cell("A" + str(rownum), serial, 6)
            + _cell("B" + str(rownum), capitals[-1], 3)
            + _cell("C" + str(rownum), values[-1], 3)
            + "</row>"
        )
    last = max(4, 3 + len(points))
    worksheet = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
        'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
        '<sheetViews><sheetView workbookViewId="0" showGridLines="0">'
        '<pane ySplit="3" topLeftCell="A4" activePane="bottomLeft" state="frozen"/>'
        '</sheetView></sheetViews><cols><col min="1" max="1" width="16" customWidth="1"/>'
        '<col min="2" max="3" width="29" customWidth="1"/></cols><sheetData>'
        + "".join(rows)
        + '</sheetData><drawing r:id="rId1"/></worksheet>'
    )
    return worksheet, capital_name, value_name, dates, capitals, values, last


def _chart(capital_name, value_name, last):
    def series(index, name, col, color):
        start = "$" + col + "$4"
        end = "$" + col + "$" + str(last)
        xref = "'Historia'!$A$4:$A$" + str(last)
        yref = "'Historia'!" + start + ":" + end
        title_ref = "'Historia'!$" + col + "$3"
        return (
            f'<c:ser><c:idx val="{index}"/><c:order val="{index}"/>'
            f"<c:tx><c:strRef><c:f>{title_ref}</c:f></c:strRef></c:tx>"
            f'<c:spPr><a:ln w="28575"><a:solidFill><a:srgbClr val="{color}"/>'
            '</a:solidFill></a:ln></c:spPr><c:marker><c:symbol val="none"/></c:marker>'
            f"<c:xVal><c:numRef><c:f>{xref}</c:f></c:numRef></c:xVal>"
            f"<c:yVal><c:numRef><c:f>{yref}</c:f></c:numRef></c:yVal></c:ser>"
        )

    return (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<c:chartSpace xmlns:c="http://schemas.openxmlformats.org/drawingml/2006/chart" '
        'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"><c:lang val="pl-PL"/>'
        "<c:chart><c:title><c:tx><c:rich><a:bodyPr/><a:lstStyle/><a:p>"
        '<a:r><a:rPr lang="pl-PL" sz="1400" b="1"/><a:t>Historia portfela</a:t></a:r>'
        "</a:p></c:rich></c:tx></c:title><c:plotArea><c:layout/><c:scatterChart>"
        '<c:scatterStyle val="line"/><c:varyColors val="0"/>'
        + series(0, capital_name, "B", "4472C4")
        + series(1, value_name, "C", "ED7D31")
        + '<c:axId val="100001"/><c:axId val="100002"/></c:scatterChart>'
        '<c:valAx><c:axId val="100001"/><c:scaling><c:orientation val="minMax"/></c:scaling>'
        '<c:delete val="0"/><c:axPos val="b"/><c:majorGridlines/>'
        '<c:numFmt formatCode="dd.mm.yyyy" sourceLinked="0"/>'
        '<c:crossAx val="100002"/><c:crosses val="autoZero"/></c:valAx>'
        '<c:valAx><c:axId val="100002"/><c:scaling><c:orientation val="minMax"/></c:scaling>'
        '<c:delete val="0"/><c:axPos val="l"/><c:majorGridlines/>'
        '<c:title><c:tx><c:rich><a:bodyPr/><a:lstStyle/><a:p><a:r><a:rPr lang="pl-PL"/>'
        "<a:t>Wartość (PLN)</a:t></a:r></a:p></c:rich></c:tx></c:title>"
        '<c:numFmt formatCode="#,##0.00 &quot;PLN&quot;" sourceLinked="0"/>'
        '<c:crossAx val="100001"/><c:crosses val="autoZero"/></c:valAx></c:plotArea>'
        '<c:legend><c:legendPos val="b"/></c:legend><c:plotVisOnly val="1"/>'
        '<c:dispBlanksAs val="gap"/></c:chart></c:chartSpace>'
    )


def build_workbook(portfolio, history):
    sheet2, capital_name, value_name, _, _, _, last = _history(history)
    output = BytesIO()
    with ZipFile(output, "w", ZIP_DEFLATED) as book:
        book.writestr(
            "[Content_Types].xml",
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
            '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
            '<Default Extension="xml" ContentType="application/xml"/>'
            '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
            '<Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
            '<Override PartName="/xl/worksheets/sheet2.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
            '<Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>'
            '<Override PartName="/xl/drawings/drawing1.xml" ContentType="application/vnd.openxmlformats-officedocument.drawing+xml"/>'
            '<Override PartName="/xl/charts/chart1.xml" ContentType="application/vnd.openxmlformats-officedocument.drawingml.chart+xml"/>'
            "</Types>",
        )
        book.writestr(
            "_rels/.rels",
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/>'
            "</Relationships>",
        )
        book.writestr(
            "xl/workbook.xml",
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
            '<bookViews><workbookView activeTab="0"/></bookViews><sheets>'
            '<sheet name="Zestawienie" sheetId="1" r:id="rId1"/>'
            '<sheet name="Historia" sheetId="2" r:id="rId2"/>'
            '</sheets><calcPr calcMode="auto" fullCalcOnLoad="1"/></workbook>',
        )
        book.writestr(
            "xl/_rels/workbook.xml.rels",
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/>'
            '<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet2.xml"/>'
            '<Relationship Id="rId3" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/>'
            "</Relationships>",
        )
        book.writestr(
            "xl/styles.xml",
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
            '<numFmts count="3"><numFmt numFmtId="164" formatCode="#,##0.00"/>'
            '<numFmt numFmtId="165" formatCode="#,##0.0000"/>'
            '<numFmt numFmtId="166" formatCode="#,##0.########"/></numFmts>'
            '<fonts count="2"><font><sz val="11"/><name val="Aptos"/></font>'
            '<font><b/><color rgb="FFFFFFFF"/><sz val="11"/><name val="Aptos Display"/></font></fonts>'
            '<fills count="3"><fill><patternFill patternType="none"/></fill>'
            '<fill><patternFill patternType="gray125"/></fill>'
            '<fill><patternFill patternType="solid"><fgColor rgb="FF24324A"/>'
            '<bgColor indexed="64"/></patternFill></fill></fills>'
            '<borders count="1"><border><left/><right/><top/><bottom/><diagonal/></border></borders>'
            '<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>'
            '<cellXfs count="7"><xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/>'
            '<xf numFmtId="0" fontId="1" fillId="2" borderId="0" xfId="0" applyFont="1" applyFill="1"/>'
            '<xf numFmtId="0" fontId="1" fillId="2" borderId="0" xfId="0" applyFont="1" applyFill="1"/>'
            '<xf numFmtId="164" fontId="0" fillId="0" borderId="0" xfId="0" applyNumberFormat="1"/>'
            '<xf numFmtId="166" fontId="0" fillId="0" borderId="0" xfId="0" applyNumberFormat="1"/>'
            '<xf numFmtId="165" fontId="0" fillId="0" borderId="0" xfId="0" applyNumberFormat="1"/>'
            '<xf numFmtId="14" fontId="0" fillId="0" borderId="0" xfId="0" applyNumberFormat="1"/>'
            '</cellXfs><cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles></styleSheet>',
        )
        book.writestr("xl/worksheets/sheet1.xml", _positions(portfolio))
        book.writestr("xl/worksheets/sheet2.xml", sheet2)
        book.writestr(
            "xl/worksheets/_rels/sheet2.xml.rels",
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/drawing" Target="../drawings/drawing1.xml"/>'
            "</Relationships>",
        )
        book.writestr(
            "xl/drawings/drawing1.xml",
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            "<xdr:wsDr "
            'xmlns:xdr="http://schemas.openxmlformats.org/drawingml/2006/spreadsheetDrawing" '
            'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" '
            'xmlns:c="http://schemas.openxmlformats.org/drawingml/2006/chart" '
            'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
            "<xdr:twoCellAnchor><xdr:from><xdr:col>0</xdr:col><xdr:colOff>0</xdr:colOff>"
            "<xdr:row>4</xdr:row><xdr:rowOff>0</xdr:rowOff></xdr:from>"
            "<xdr:to><xdr:col>12</xdr:col><xdr:colOff>0</xdr:colOff>"
            "<xdr:row>23</xdr:row><xdr:rowOff>0</xdr:rowOff></xdr:to>"
            '<xdr:graphicFrame macro=""><xdr:nvGraphicFramePr>'
            '<xdr:cNvPr id="2" name="Historia portfela"/><xdr:cNvGraphicFramePr/>'
            "</xdr:nvGraphicFramePr>"
            '<xdr:xfrm><a:off x="0" y="0"/><a:ext cx="0" cy="0"/></xdr:xfrm>'
            '<a:graphic><a:graphicData uri="http://schemas.openxmlformats.org/drawingml/2006/chart">'
            '<c:chart r:id="rId1"/></a:graphicData></a:graphic>'
            "</xdr:graphicFrame><xdr:clientData/></xdr:twoCellAnchor></xdr:wsDr>",
        )
        book.writestr(
            "xl/drawings/_rels/drawing1.xml.rels",
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/chart" Target="../charts/chart1.xml"/>'
            "</Relationships>",
        )
        book.writestr("xl/charts/chart1.xml", _chart(capital_name, value_name, last))
    return output.getvalue()
