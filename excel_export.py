"""Build clean Excel workbooks from saved SQLite content and formatting."""

from i18n import gettext as _

from copy import copy
from datetime import datetime
from io import BytesIO
import os
from pathlib import Path
import posixpath
import re
from tempfile import NamedTemporaryFile
from xml.etree import ElementTree
from zipfile import ZipFile
from zoneinfo import ZoneInfo

from openpyxl import load_workbook
from openpyxl.cell.rich_text import CellRichText, TextBlock
from openpyxl.styles import Font


# Bare saved text has no template to inherit from. Explicit saved run styles
# always take precedence over this export fallback.
EDITOR_FONT = Font(name='Times New Roman', sz=12, color='FF000000')


def html_to_rich_text(html, base_font=None):
    from excel_clean import RichHTML
    return CellRichText(RichHTML(html, base_font or EDITOR_FONT).parts)


def _rich_text_tree(value):
    """Serialize complete run styles and preserve even whitespace-only runs.

    openpyxl omits xml:space on whitespace-only text. Excel can then treat a
    newline-only run as empty and repair its string properties on opening.
    It also omits false bold/italic and no-underline properties, which would
    otherwise inherit the old cell style instead of the editor's defaults.
    """
    tree = value.to_tree()
    for run, block in zip(tree, value):
        properties = run.find('rPr')
        if isinstance(block, TextBlock):
            for name, setting in (
                ('b', '1' if block.font.b else '0'),
                ('i', '1' if block.font.i else '0'),
                ('strike', '1' if block.font.strike else '0'),
                ('u', block.font.u or 'none'),
                ('vertAlign', block.font.vertAlign or 'baseline'),
            ):
                item = properties.find(name)
                if item is None:
                    item = ElementTree.SubElement(properties, name)
                item.set('val', setting)
        run.find('t').set('{http://www.w3.org/XML/1998/namespace}space', 'preserve')
    return tree


def _worksheet_part(archive, title):
    workbook = ElementTree.fromstring(archive.read('xl/workbook.xml'))
    ns = {'s': 'http://schemas.openxmlformats.org/spreadsheetml/2006/main'}
    relationships = ElementTree.fromstring(archive.read('xl/_rels/workbook.xml.rels'))
    targets = {item.attrib['Id']: item.attrib['Target'] for item in relationships}
    for sheet in workbook.findall('s:sheets/s:sheet', ns):
        if sheet.attrib['name'] == title:
            identifier = sheet.attrib['{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id']
            target = targets[identifier]
            return posixpath.normpath(target.lstrip('/') if target.startswith('/') else posixpath.join('xl', target))
    raise ValueError(_('Worksheet {value1} is absent from the saved template.', value1=repr(title)))


def workbook_bytes(store, *, snapshot=None):
    """One clean worksheet, using only the selected collection's saved data."""
    from excel_clean import snapshots_workbook_bytes
    snapshot = snapshot if snapshot is not None else store.export_snapshot()
    return snapshots_workbook_bytes([(snapshot['dataset']['sheet_name'], snapshot)])


def _write_atomic(path, payload, *, overwrite=False):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with NamedTemporaryFile(dir=path.parent, prefix='.parallel-words-', delete=False) as stream:
            temporary = Path(stream.name)
            stream.write(payload)
            stream.flush()
            os.fsync(stream.fileno())
        if overwrite:
            os.chmod(temporary, path.stat().st_mode & 0o777)
            os.replace(temporary, path)
        else:
            os.link(temporary, path)  # Atomic creation; an existing file is never replaced.
        return path
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def export_timestamped(store, directory, *, now=None):
    """Create a fresh .xlsx, with local date/time and offset in its name."""
    source = Path(store.metadata['source_name'])
    stamp = (now or datetime.now(ZoneInfo('Europe/Bucharest'))).strftime('%Y-%m-%d_%H-%M-%S_%f%z')
    payload = workbook_bytes(store)
    for sequence in range(1000):
        suffix = f'_{sequence}' if sequence else ''
        path = Path(directory) / f'{source.stem}_{stamp}{suffix}.xlsx'
        try:
            return _write_atomic(path, payload)
        except FileExistsError:
            continue
    raise FileExistsError(_('Could not allocate a new timestamped export filename.'))


def combined_workbook_bytes(collections):
    """One clean worksheet per selected collection, without source templates."""
    from excel_clean import snapshots_workbook_bytes
    collections = list(collections)
    if len(collections) < 2:
        raise ValueError(_('Choose at least two collections for a combined workbook.'))
    return snapshots_workbook_bytes([(name, store.export_snapshot()) for name, store in collections])


def export_collections_timestamped(collections, directory, *, now=None):
    """Create a distinct .xlsx file containing only the selected collection sheets."""
    stamp = (now or datetime.now(ZoneInfo('Europe/Bucharest'))).strftime('%Y-%m-%d_%H-%M-%S_%f%z')
    payload = combined_workbook_bytes(collections)
    for sequence in range(1000):
        suffix = f'_{sequence}' if sequence else ''
        try:
            return _write_atomic(Path(directory)/f'Parallel_Words_{stamp}{suffix}.xlsx',payload)
        except FileExistsError:
            continue
    raise FileExistsError(_('Could not allocate a new timestamped export filename.'))


def overwrite_sheet(store, workbook_path, *, sheet_name=None):
    """Explicitly replace one existing worksheet, retaining other sheets.

    This opt-in helper copies the clean database export into an existing file.
    This function is never called by the website.
    """
    path = Path(workbook_path)
    title = sheet_name or store.metadata['sheet_name']
    source = load_workbook(BytesIO(workbook_bytes(store)), rich_text=True)
    target = None
    try:
        target = load_workbook(path, rich_text=True, keep_vba=path.suffix.lower() == '.xlsm')
        if title not in target.sheetnames:
            raise ValueError(_('Worksheet {value1} does not exist in {value2}.', value1=repr(title), value2=path.name))
        # A clean single export has exactly one sheet; its title may have been
        # made Excel-safe (for example the reserved name "History").
        original = source.worksheets[0]
        sheet = target[title]
        for merged in list(sheet.merged_cells.ranges):
            sheet.unmerge_cells(str(merged))
        sheet.delete_rows(1, sheet.max_row)
        sheet.row_dimensions.clear()
        sheet.column_dimensions.clear()
        for row in original:
            for cell in row:
                destination = sheet.cell(cell.row, cell.column, copy(cell.value))
                destination.data_type = cell.data_type
                destination.font = copy(cell.font)
                destination.fill = copy(cell.fill)
                destination.border = copy(cell.border)
                destination.alignment = copy(cell.alignment)
                destination.number_format = cell.number_format
                destination.protection = copy(cell.protection)
                destination.comment = copy(cell.comment)
                if cell.hyperlink:
                    destination.hyperlink = copy(cell.hyperlink)
        for name in ('row_dimensions', 'column_dimensions'):
            for key, value in getattr(original, name).items():
                dimension = type(value)(sheet, index=key)
                for attribute in ('hidden', 'outlineLevel', 'collapsed', 'height', 'thickTop', 'thickBot', 'width', 'min', 'max', 'bestFit'):
                    if hasattr(value, attribute):
                        setattr(dimension, attribute, getattr(value, attribute))
                for attribute in ('font', 'fill', 'border', 'alignment', 'number_format', 'protection'):
                    setattr(dimension, attribute, copy(getattr(value, attribute)))
                getattr(sheet, name)[key] = dimension
        for merged in original.merged_cells.ranges:
            sheet.merge_cells(str(merged))
        sheet.freeze_panes = original.freeze_panes
        sheet.print_title_rows = original.print_title_rows
        sheet.print_title_cols = original.print_title_cols
        for name in ('sheet_format', 'sheet_properties', 'print_options', 'page_margins', 'page_setup', 'protection', 'auto_filter', 'data_validations', 'conditional_formatting'):
            setattr(sheet, name, copy(getattr(original, name)))
        output = BytesIO()
        target.save(output)
        return _write_atomic(path, output.getvalue(), overwrite=True)
    finally:
        source.close()
        if target is not None:
            target.close()
