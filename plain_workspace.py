"""Build the plain-table view using the shared grid/editor payload contract."""

from secrets import token_hex

from flask import request, session, url_for

from i18n import gettext as _
from search_highlighting import highlight_content
from search_query import SearchQuery, SearchError


def context(store, preferences, editor, authorized, tokens, config, collection_name, collection_options):
    live = request.args.get('live') == '1'
    prefs = {'edit_mode':request.args.get('editing') == '1'} if live else preferences
    edit_mode = bool(prefs.get('edit_mode',False) and authorized)
    columns = store.column_definitions()
    names = [c['name'] for c in columns]
    if 'reset' in request.args:
        prefs.pop('search',None)
    saved = prefs.get('search',{})
    if 'search' in request.args and 'reset' not in request.args:
        saved = {'query':request.args.get('q',''), 'column':request.args.getlist('column'),
                 'diacritics':request.args.get('diacritics') == '1', 'regex':request.args.get('regex') == '1'}
    criteria = {'query':saved.get('query',''), 'label':[],
                'column':[c for c in saved.get('column',[]) if c in names],
                'diacritics':bool(saved.get('diacritics')), 'regex':bool(saved.get('regex'))}
    error, notice, matcher = None, None, None
    try:
        matcher = SearchQuery(criteria['query'],diacritics=criteria['diacritics'],regex=criteria['regex'],
                              timeout=config['SEARCH_REGEX_TIMEOUT_SECONDS'])
        criteria['query'] = matcher.query
        if matcher.changed and config['SEARCH_SHOW_NOTICES']:
            notice = _('The search box shows the normalized query used.')
        rows, cells = store.plain_rows(matcher,criteria['column'])
    except SearchError as exception:
        error, rows, cells = str(exception), [], {}
    if 'plaintext' in request.args:
        prefs['plaintext'] = request.args.get('plaintext') == '1'
    plaintext = prefs.get('plaintext',False)
    session.setdefault('edit_csrf', token_hex(32))
    definitions = [{'id':c['id'],'title':c['name'],'field':f"content_{c['id']}"} for c in columns]
    grid_rows = []
    for row in rows:
        item = {'id':str(row['id']), 'label':'', 'label_number':row['label_number'],
                'default_text_color':None, 'backgrounds':{}, 'highlights':{}, 'editors':{},
                'sort_values':{}, 'delete_token':None}
        if edit_mode:
            item['delete_token'] = tokens.dumps({'editor_session':editor['session_id'],
                'dataset':store.metadata['id'], 'kind':'row','etimon':None,'label':'',
                'label_number':row['label_number'], 'version':store.deletion_version(None,'',row['label_number'])})
        for column in definitions:
            cell = cells.get((row['id'],column['id']),{})
            key = (None,'',row['label_number'],column['title'])
            current = store.cell(key)
            field = column['field']
            html, text = cell.get('content',''), cell.get('plaintext_content','')
            item[field] = text if plaintext else html
            item['sort_values'][field] = text.casefold()
            item['editors'][field] = {'id':current['id'], 'html':html, 'line_height':current['line_height'],
                'token':tokens.dumps([store.metadata['id'],row['id'],column['id'],current['revision'],row['generation'],editor['session_id'] if editor else None])}
            if not error and (not criteria['column'] or column['title'] in criteria['column']):
                try:
                    highlighted = highlight_content(item[field],criteria['query'],plaintext=plaintext,matcher=matcher,search_text=text)
                    if highlighted is not None:
                        item['highlights'][field] = highlighted
                except SearchError as exception:
                    error = str(exception)
        grid_rows.append(item)
    if error:
        for row in grid_rows:
            row['highlights'] = {}
    else:
        prefs['search'] = criteria
    count = store.connection.execute('SELECT count(*) FROM row_metadata WHERE trash_id IS NULL').fetchone()[0]
    payload = {'collection_type':'plain', 'structure_version':store.structure_version(),
        'auth':{'authenticated':authorized, 'name':editor['name'] if authorized else None,
                'identity':editor['session_id'] if authorized else None,
                'configured':config['editor_configured'],'login_url':url_for('login_editor'),'logout_url':url_for('logout_editor')},
        'dataset':store.metadata['id'], 'content_version':store.content_version(),
        'refresh_ms':config['LIVE_REFRESH_SECONDS']*1000,
        'editor':{'normalize_pasted_font':config['EDITOR_NORMALIZE_PASTED_FONT']},
        'collection_name':collection_name, 'collection_options':collection_options,
        'source_label':f"{store.metadata['source_name']} · {store.metadata['sheet_name']}",
        'initial_column':names[0] if names else '', 'filters':{'label':[],'column':names},
        'urls':{name:url_for(endpoint) for name,endpoint in {
            'index':'index','cell':'save_cell','mode':'set_mode','rows':'add_row','etymons':'add_etymon',
            'trash':'delete_entry','export':'export_excel','changes':'content_changes','columns':'change_columns',
            'edit_start':'begin_cell_edit','edit_heartbeat':'heartbeat_cell_edit','edit_finish':'finish_cell_edit'}.items()},
        'etimon':None, 'plaintext':plaintext, 'columns':definitions, 'rows':grid_rows,
        'first_match':next(({'row':r['id'],'field':c['field']} for r in grid_rows for c in definitions if c['field'] in r['highlights']),None),
        'criteria':criteria, 'search_error':error,'search_notice':notice,
        'title':f'{collection_name} · Parallel Words','csrf':session['edit_csrf'],'edit_mode':edit_mode,
        'total':count,'delete_etymon_token':None,'etymon_name':''}
    return dict(grid_payload=payload, plain_table=True, collection_name=collection_name,
        collection_options=collection_options, page_title=payload['title'], criteria=criteria,
        search_error=error,search_notice=notice, total=count, edit_mode=edit_mode,editor_name=payload['auth']['name'],
        columns=names,labels=[],initial_column_name=payload['initial_column'],plaintext=plaintext,
        grid_columns=definitions,table_columns=names,table_rows=grid_rows, selected=None,
        max_search_length=config['MAX_SEARCH_LENGTH'],highlight_color=config['SEARCH_HIGHLIGHT_COLOR'],
        reveal_results=not live and 'search' in request.args and 'reset' not in request.args)
