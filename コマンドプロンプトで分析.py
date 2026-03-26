import pandas as pd
import tkinter as tk
from tkinter import filedialog
import os
import re
from datetime import datetime
import itertools
from collections import Counter
import webbrowser
import json
import html as html_lib
import sys 

# --- 設定 ---
TARGET_POS = {'名詞'} 
STOP_WORDS = {
    'もの', 'こと', 'よう', 'それ', 'これ', 'あれ', 'の', 'ん', '私', '俺', '僕', 
    '自分', '今日', '動画', 'さん', 'やつ', 'ため', 'そう', '中', '方', 'あと', 
    'とき', '時', 'www', 'w', '笑', '草', 'ー', 'カ', 'ナ', '指定', 'なし', '大丈夫',
    'みたい', '感じ', '気', '何', 'とこ', 'ところ'
}

# ネットワークのノード用カラーパレット
COLORS = [
    {'bg': '#E1F5FE', 'border': '#81D4FA'}, # グループ1: 青系
    {'bg': '#FFEBEE', 'border': '#EF9A9A'}, # グループ2: 赤系
    {'bg': '#E8F5E9', 'border': '#A5D6A7'}, # グループ3: 緑系
    {'bg': '#FFF3E0', 'border': '#FFCC80'}, # グループ4: オレンジ系
    {'bg': '#F3E5F5', 'border': '#CE93D8'}  # グループ5: 紫系
]
COMMON_COLOR = {'bg': '#EEEEEE', 'border': '#BDBDBD'} # 複数グループ共通: グレー

def select_files():
    root = tk.Tk()
    root.withdraw()
    root.attributes('-topmost', True)
    file_paths = filedialog.askopenfilenames(
        title="分析するファイルを選択してください",
        filetypes=[("CSV/Excel files", "*.csv *.xlsx *.xls"), ("All files", "*.*")]
    )
    return list(file_paths)

def read_file_raw(file_path):
    _, ext = os.path.splitext(file_path)
    if ext.lower() == '.csv':
        return pd.read_csv(file_path, header=None)
    elif ext.lower() in ['.xlsx', '.xls']:
        return pd.read_excel(file_path, header=None)
    return None

def parse_numeric_condition(text, value):
    if text == "指定なし":
        return True
    try:
        value = float(value)
    except:
        return False
        
    match_range = re.search(r'(\d+)以上(\d+)以下', text)
    match_over = re.search(r'(\d+)以上', text)
    match_under = re.search(r'(\d+)以下', text)
    
    if match_range:
        return float(match_range.group(1)) <= value <= float(match_range.group(2))
    elif match_over:
        return value >= float(match_over.group(1))
    elif match_under:
        return value <= float(match_under.group(1))
    return True

def create_cooccurrence_network(datasets, output_html="network_graph_integrated.html", min_edge_weight=3, top_words_limit=80):
    print(f"\n========================================")
    print(f" ネットワーク生成を開始します...")
    print(f"========================================\n")
    
    use_mecab = False
    try:
        import MeCab
        import unidic_lite
        tagger = MeCab.Tagger(f'-r "" -d "{unidic_lite.DICDIR}"')
        use_mecab = True
        print("🚀 超高速エンジン(MeCab)で解析を開始します！")
    except Exception as e:
        print(f"⚠️ MeCabの起動をスキップし、標準エンジン(Janome)で解析します（少し時間がかかります）。")
        from janome.tokenizer import Tokenizer
        t = Tokenizer()

    num_datasets = len(datasets)
    
    total_progress = 0.0
    def update_progress(increment, message=""):
        nonlocal total_progress
        total_progress += increment
        display_progress = min(100, int(total_progress))
        sys.stdout.write(f"\r⏳ 作業完了度: {display_progress:3d}% ... {message}".ljust(80))
        sys.stdout.flush()

    update_progress(0, "形態素解析の準備中")

    # --- 1. 形態素解析と各グループの上位単語抽出 ---
    morph_weight = 30.0 / num_datasets if num_datasets > 0 else 0
    for i, data in enumerate(datasets):
        df_filtered = data['filtered']
        comments = df_filtered[1].fillna("").astype(str).tolist()
        total_comments = len(comments)

        sentences_words = []
        for j, comment in enumerate(comments):
            if j % 500 == 0:
                update_progress(0, f"[{data['name']}] 文章を単語に分解中... ({j} / {total_comments}件)")

            words = []
            if use_mecab:
                node = tagger.parseToNode(comment)
                while node:
                    surface = node.surface
                    pos = node.feature.split(',')[0]
                    if pos in TARGET_POS and surface not in STOP_WORDS and len(surface) > 1:
                        words.append(surface)
                    node = node.next
            else:
                tokens = t.tokenize(comment)
                for token in tokens:
                    pos = token.part_of_speech.split(',')[0]
                    if pos in TARGET_POS and token.surface not in STOP_WORDS and len(token.surface) > 1:
                        words.append(token.surface)
                
            if words:
                sentences_words.append(list(set(words)))
                
        data['sentences_words'] = sentences_words
        
        all_words_in_group = list(itertools.chain.from_iterable(sentences_words))
        word_counts_in_group = Counter(all_words_in_group)
        top_words = [w for w, c in word_counts_in_group.most_common(top_words_limit)]
        
        data['top_words_set'] = set(top_words)
        data['word_counts'] = word_counts_in_group
        
        update_progress(morph_weight, f"[{data['name']}] 形態素解析完了！")

    global_target_nodes = set()
    for data in datasets:
        global_target_nodes.update(data['top_words_set'])
        
    global_word_counts = Counter(list(itertools.chain.from_iterable([w for d in datasets for w in d['sentences_words']])))

    # --- 2. 各ネットワーク用データの構築 ---
    networks_json_data = []
    net_weight = 20.0 / (num_datasets + 1)

    # 各グループ単独のネットワーク
    for i, data in enumerate(datasets):
        g_name = data['name']
        color = COLORS[i % len(COLORS)]
        
        edge_counts = Counter()
        for words in data['sentences_words']:
            filtered_words = [w for w in words if w in data['top_words_set']]
            for w1, w2 in itertools.combinations(filtered_words, 2):
                pair = (w2, w1) if w1 > w2 else (w1, w2)
                edge_counts[pair] += 1
                
        counts_vals = data['word_counts'].values()
        max_c = max(counts_vals) if counts_vals else 1
                
        nodes_list = []
        for word in data['top_words_set']:
            count = data['word_counts'][word]
            font_size = 14 + (count / max_c) * 40
            
            nodes_list.append({
                'id': word, 'label': word, 'shape': 'ellipse',
                'color': {'background': color['bg'], 'border': color['border']},
                'font': {'size': font_size, 'color': '#333333', 'face': 'Helvetica Neue, Arial', 'bold': True},
                'margin': 10,
                'belonging_groups': [g_name] 
            })
            
        edges_list = []
        for (w1, w2), count in sorted(edge_counts.items(), key=lambda x: x[1], reverse=True)[:150]:
            if count >= min_edge_weight:
                edges_list.append({'from': w1, 'to': w2, 'value': count})
                
        networks_json_data.append({
            'id': f"network_group_{i}",
            'title': f"{g_name} 単独のネットワーク",
            'type': 'single',
            'nodes': nodes_list,
            'edges': edges_list
        })
        update_progress(net_weight, f"[{g_name}] ネットワーク構築完了")

    # 総合まとめネットワーク
    global_edge_counts = Counter()
    for data in datasets:
        for words in data['sentences_words']:
            filtered_words = [w for w in words if w in global_target_nodes]
            for w1, w2 in itertools.combinations(filtered_words, 2):
                pair = (w2, w1) if w1 > w2 else (w1, w2)
                global_edge_counts[pair] += 1
                
    counts_vals_global = [global_word_counts[w] for w in global_target_nodes]
    max_c_global = max(counts_vals_global) if counts_vals_global else 1

    global_nodes_list = []
    for word in global_target_nodes:
        count = global_word_counts[word]
        font_size = 14 + (count / max_c_global) * 40
        
        belonging_groups_indices = [i for i, data in enumerate(datasets) if word in data['top_words_set']]
        belonging_group_names = [datasets[i]['name'] for i in belonging_groups_indices]
        
        if len(belonging_groups_indices) == 1:
            node_color = COLORS[belonging_groups_indices[0] % len(COLORS)]
        else:
            node_color = COMMON_COLOR
            
        global_nodes_list.append({
            'id': word, 'label': word, 'shape': 'ellipse',
            'color': {'background': node_color['bg'], 'border': node_color['border']},
            'font': {'size': font_size, 'color': '#333333', 'face': 'Helvetica Neue, Arial', 'bold': True},
            'margin': 10,
            'belonging_groups': belonging_group_names 
        })
        
    global_edges_list = []
    for (w1, w2), count in sorted(global_edge_counts.items(), key=lambda x: x[1], reverse=True)[:300]:
        if count >= min_edge_weight:
            global_edges_list.append({'from': w1, 'to': w2, 'value': count})
            
    networks_json_data.append({
        'id': "network_combined",
        'title': "全グループ 総合まとめネットワーク",
        'type': 'combined',
        'nodes': global_nodes_list,
        'edges': global_edges_list
    })
    update_progress(net_weight, "総合ネットワーク構築完了")

    # --- 3. 詳細データの事前計算 ---
    node_details = {}
    num_nodes = len(global_target_nodes)
    calc_weight = 40.0 / num_nodes if num_nodes > 0 else 0
    
    dataset_caches = []
    for data in datasets:
        dataset_caches.append({
            'name': data['name'],
            'total_full': len(data['full']),
            'total_filtered': len(data['filtered']),
            'full_texts': data['full'][1].fillna("").astype(str).tolist(),
            'filtered_texts': data['filtered'][1].fillna("").astype(str).tolist(),
            'filtered_likes': pd.to_numeric(data['filtered'][2], errors='coerce').fillna(0).tolist(),
            'filtered_replies': pd.to_numeric(data['filtered'][3], errors='coerce').fillna(0).tolist(),
            'filtered_dates': data['filtered'][0].dt.strftime('%Y-%m-%d').fillna("不明").tolist(),
            'filtered_files': data['filtered']['Source_File'].fillna("不明").astype(str).tolist()
        })

    for idx, word in enumerate(global_target_nodes):
        node_details[word] = {}
        for cache in dataset_caches:
            g_name = cache['name']
            total_full = cache['total_full']
            total_filtered = cache['total_filtered']

            count_full = sum(1 for text in cache['full_texts'] if word in text)
            ratio_full = (count_full / total_full * 100) if total_full > 0 else 0

            relevant_indices = [i for i, text in enumerate(cache['filtered_texts']) if word in text]
            count_filtered = len(relevant_indices)
            ratio_filtered = (count_filtered / total_filtered * 100) if total_filtered > 0 else 0

            relevant_comments = [{
                'text': cache['filtered_texts'][idx_val], 
                'likes': cache['filtered_likes'][idx_val], 
                'replies': cache['filtered_replies'][idx_val], 
                'date': cache['filtered_dates'][idx_val],
                'source_file': cache['filtered_files'][idx_val]
            } for idx_val in relevant_indices]
            
            relevant_comments.sort(key=lambda x: x['likes'], reverse=True)
            
            formatted_top3 = []
            for j, item in enumerate(relevant_comments[:3], 1):
                disp_text = html_lib.escape(item['text']).replace('\n', '<br>')
                formatted_top3.append({
                    'rank': j, 
                    'text': disp_text, 
                    'likes': int(item['likes']), 
                    'replies': int(item['replies']), 
                    'date': item['date'],
                    'source_file': item['source_file']
                })

            node_details[word][g_name] = {
                'stats_full': {'ratio': round(ratio_full, 1), 'count': count_full, 'total': total_full},
                'stats_filtered': {'ratio': round(ratio_filtered, 1), 'count': count_filtered, 'total': total_filtered},
                'top_comments': formatted_top3
            }
            
        update_progress(calc_weight, f"詳細データ計算中... ({idx+1}/{num_nodes})")

    # --- 4. HTML出力構築 ---
    update_progress(5, "HTMLファイル生成中...")
    
    network_divs_html = ""
    for net in networks_json_data:
        network_divs_html += f"""
        <div class="network-section">
            <div class="network-title">{net['title']}</div>
            <div id="{net['id']}" class="network-container"></div>
        </div>
        """

    legend_html = '<div class="panel-box" id="legend-box"><div style="font-weight:bold; margin-bottom:8px; border-bottom:1px solid #ccc; padding-bottom:4px;">単語の由来（色分け）</div>'
    for i, data in enumerate(datasets):
        color = COLORS[i % len(COLORS)]
        legend_html += f'<div class="legend-item"><span class="legend-color" style="background-color:{color["bg"]}; border-color:{color["border"]}"></span>{data["name"]} 特有</div>'
    legend_html += f'<div class="legend-item"><span class="legend-color" style="background-color:{COMMON_COLOR["bg"]}; border-color:{COMMON_COLOR["border"]}"></span>複数グループ共通</div></div>'

    networks_json_str = json.dumps(networks_json_data, ensure_ascii=False).replace("</script>", "<\\/script>")
    node_details_json_str = json.dumps(node_details, ensure_ascii=False).replace("</script>", "<\\/script>")

    html_content = f"""
    <!DOCTYPE html>
    <html>
    <head>
        <meta charset="utf-8">
        <title>共起ネットワーク統合分析ツール</title>
        <script type="text/javascript" src="https://unpkg.com/vis-network/standalone/umd/vis-network.min.js"></script>
        <style>
            body {{ margin: 0; padding: 20px; font-family: 'Helvetica Neue', Arial, sans-serif; background-color: #f8f9fa; }}
            .main-layout {{ display: flex; }}
            .left-column {{ flex: 1; margin-right: 480px; }}
            .network-section {{ margin-bottom: 50px; background: #fff; padding: 15px; border-radius: 8px; box-shadow: 0 4px 10px rgba(0,0,0,0.05); }}
            .network-title {{ font-size: 20px; font-weight: bold; margin-bottom: 15px; color: #2c3e50; border-left: 5px solid #007bff; padding-left: 10px; }}
            .network-container {{ width: 100%; height: 85vh; min-height: 700px; border: 1px solid #e0e0e0; border-radius: 4px; background-color: #ffffff; }}
            
            #right-sidebar {{ position: fixed; top: 20px; right: 20px; width: 440px; height: 95vh; display: flex; flex-direction: column; gap: 15px; z-index: 1000; }}
            .panel-box {{ background-color: rgba(255, 255, 255, 0.98); border: 1px solid #ccc; border-radius: 8px; padding: 15px; box-shadow: 0 2px 10px rgba(0,0,0,0.1); }}
            
            .legend-item {{ margin-bottom: 5px; display: flex; align-items: center; font-size: 13px; }}
            .legend-color {{ display: inline-block; width: 14px; height: 14px; border-radius: 50%; border-width: 1px; border-style: solid; margin-right: 8px; }}
            
            #info-panel {{ flex: 1; background-color: rgba(255, 255, 255, 0.98); border: 1px solid #ddd; border-radius: 8px; padding: 15px; box-shadow: 0 4px 15px rgba(0,0,0,0.2); overflow-y: auto; display: none; position: relative; }}
            #info-panel h3 {{ margin-top: 0; border-bottom: 2px solid #007bff; padding-bottom: 8px; color: #007bff; font-size: 18px; }}
            .group-title {{ background-color: #f1f3f5; padding: 8px 10px; border-radius: 4px; margin-top: 20px; margin-bottom: 12px; font-size: 15px; color: #495057; border-left: 4px solid #007bff; font-weight: bold; }}
            .info-section {{ margin-bottom: 15px; }}
            .info-label {{ font-weight: bold; display: block; margin-bottom: 6px; background-color: #e9ecef; padding: 4px 8px; border-radius: 4px; font-size: 13px; }}
            .info-value {{ margin-left: 8px; margin-bottom: 8px; font-size: 14px; line-height: 1.4; }}
            .comment-item {{ background-color: #fff; border-left: 4px solid #81D4FA; padding: 10px; margin-bottom: 12px; font-size: 13px; line-height: 1.5; box-shadow: 0 1px 3px rgba(0,0,0,0.1); border-radius: 0 4px 4px 0; }}
            .comment-header {{ font-weight: bold; color: #333; margin-bottom: 5px; display: flex; justify-content: space-between; font-size: 12px; }}
            .comment-date {{ color: #888; font-weight: normal; }}
            .comment-text {{ margin-bottom: 6px; word-wrap: break-word; }}
            .comment-meta {{ color: #666; font-size: 11px; text-align: right; border-top: 1px dotted #eee; padding-top: 4px; }}
            .close-btn {{ position: absolute; top: 10px; right: 15px; cursor: pointer; font-weight: bold; color: #999; font-size: 20px; }}
            .close-btn:hover {{ color: #333; }}
        </style>
    </head>
    <body>
        <div class="main-layout">
            <div class="left-column">
                {network_divs_html}
            </div>
            
            <div id="right-sidebar">
                {legend_html}
                <div id="info-panel">
                    <span class="close-btn" onclick="document.getElementById('info-panel').style.display='none'">×</span>
                    <h3 id="panel-title">単語をクリックしてください</h3>
                    <div id="panel-content">左のネットワーク上の丸(ノード)をクリックすると、ここに詳細が表示されます。</div>
                </div>
            </div>
        </div>

        <script id="net-data" type="application/json">{networks_json_str}</script>
        <script id="node-data" type="application/json">{node_details_json_str}</script>

        <script>
            window.addEventListener('DOMContentLoaded', function() {{
                try {{
                    var networksData = JSON.parse(document.getElementById('net-data').textContent);
                    var nodeDetails = JSON.parse(document.getElementById('node-data').textContent);
                    var allNetworks = [];

                    var options = {{
                        nodes: {{ 
                            borderWidth: 2, 
                            shadow: {{enabled: true, color: 'rgba(0,0,0,0.2)', size: 4, x: 2, y: 2}}
                        }},
                        edges: {{
                            hidden: true, 
                            smooth: false 
                        }},
                        physics: {{
                            enabled: true, 
                            solver: 'repulsion', 
                            repulsion: {{
                                centralGravity: 0.05,
                                springLength: 350,
                                springConstant: 0.01,
                                nodeDistance: 120,
                                damping: 0.5
                            }},
                            stabilization: {{
                                enabled: true,
                                iterations: 200,
                                fit: true
                            }}
                        }},
                        interaction: {{ hover: true, dragNodes: true }}
                    }};

                    networksData.forEach(function(netData, index) {{
                        setTimeout(function() {{
                            var container = document.getElementById(netData.id);
                            if (!container) return;
                            
                            var data = {{ 
                                nodes: new vis.DataSet(netData.nodes), 
                                edges: new vis.DataSet(netData.edges) 
                            }};
                            
                            var network = new vis.Network(container, data, options);
                            allNetworks.push(network);

                            network.on("click", function(params) {{
                                if (params.nodes.length > 0) {{
                                    var clickedNodeId = params.nodes[0];
                                    var nodeInfo = data.nodes.get(clickedNodeId);
                                    showNodeDetails(clickedNodeId, nodeInfo);
                                }} else {{
                                    document.getElementById('info-panel').style.display = 'none';
                                }}
                            }});
                        }}, index * 300);
                    }});

                    function showNodeDetails(word, nodeInfo) {{
                        var wordData = nodeDetails[word];
                        if (!wordData) return;
                        var panel = document.getElementById('info-panel');
                        var title = document.getElementById('panel-title');
                        var content = document.getElementById('panel-content');
                        
                        title.innerText = '単語: ' + word;
                        var html = '';
                        
                        var targetGroups = nodeInfo.belonging_groups || [];

                        for (var groupName in wordData) {{
                            if (!targetGroups.includes(groupName)) {{
                                continue;
                            }}

                            var data = wordData[groupName];
                            html += '<div class="group-title">' + groupName + ' のデータ</div>';
                            html += '<div class="info-section"><span class="info-label">母集団比-フィルタリング無：</span><div class="info-value">' + data.stats_full.ratio + '％ (該当' + data.stats_full.count + '件, 母集団' + data.stats_full.total + '件)<br><small style="color:#777">補足：全動画コメントに対する該当単語の出現比率</small></div></div>';
                            html += '<div class="info-section"><span class="info-label">母集団比-フィルタリング済：</span><div class="info-value">' + data.stats_filtered.ratio + '％ (該当' + data.stats_filtered.count + '件, 母集団' + data.stats_filtered.total + '件)<br><small style="color:#777">補足：フィルタリング対象コメントにおける出現比率</small></div></div>';
                            html += '<div class="info-section"><span class="info-label">該当単語を有する高評価コメントTOP3：</span>';
                            if (data.top_comments.length > 0) {{
                                data.top_comments.forEach(function(c) {{
                                    html += '<div class="comment-item"><div class="comment-header"><span>' + c.rank + '位</span><span class="comment-date">' + c.date + '</span></div><div class="comment-text">' + c.text + '</div><div class="comment-meta">ファイル: ' + c.source_file + ' | 高評価: ' + c.likes + ' | 返信数: ' + c.replies + '</div></div>';
                                }});
                            }} else {{ html += '<div class="info-value" style="color:#888;">該当コメントなし</div>'; }}
                            html += '</div>';
                        }}
                        content.innerHTML = html;
                        panel.style.display = 'block';
                        panel.scrollTop = 0;
                    }}
                }} catch(e) {{
                    console.error("ネットワークの描画中にエラーが発生しました:", e);
                }}
            }});
        </script>
    </body>
    </html>
    """

    with open(output_html, "w", encoding="utf-8") as f:
        f.write(html_content)

    update_progress(5, "出力完了！")
    print(f"\n\n★ 完了しました！")
    print(f"作成されたファイル: {output_html}")
    webbrowser.open(output_html)


def main():
    print("【共起ネットワーク統合分析ツール (複数グループ縦並び比較・詳細パネル版)】")
    
    num_str = input("ファイル群のアップロードを何回（何グループ）行いますか？ (例: 3) > ").strip()
    try:
        num_groups = int(num_str)
        if num_groups < 1:
            num_groups = 1
    except ValueError:
        print("数値が正しくありません。1回として処理します。")
        num_groups = 1

    datasets = []

    for i in range(num_groups):
        g_name = f"グループ{i+1}"
        print(f"\n========================================")
        print(f" 【{g_name} のデータ準備】")
        print(f"========================================")
        print("結合予定のプログラム（Excel/CSVファイル群）を一斉アップロードしてください")
        
        files = select_files()
        if not files:
            print(f"{g_name} のファイルが選択されませんでした。スキップします。")
            continue

        print(f"{len(files)}個のファイルを読み込んでいます...")
        dfs_data = []
        
        for f in files:
            df = read_file_raw(f)
            if df is not None:
                temp_df = df.iloc[4:].copy()
                temp_df['Source_File'] = os.path.basename(f)
                dfs_data.append(temp_df)
                
        if not dfs_data:
            print("有効なデータが読み込めませんでした。")
            continue

        full_data = pd.concat(dfs_data, axis=0, ignore_index=True)

        numeric_cols = [c for c in full_data.columns if c != 'Source_File']
        rename_dict = {c: idx for idx, c in enumerate(numeric_cols)}
        full_data = full_data.rename(columns=rename_dict)
        
        full_data[0] = pd.to_datetime(full_data[0], errors='coerce') 

        print("\n--- 期間指定モードを選択してください ---")
        print("1: 範囲指定 (開始年月 ～ 終了年月)")
        print("2: 毎年特定月指定 (例: 毎年12月と1月)")
        mode = input("番号を入力 (1 or 2) [Enterでスキップ] > ").strip()

        filtered_df = full_data.copy()

        if mode == "1":
            print("\n--- 範囲指定 ---")
            start_str = input("開始年月 (例: 2022年02月) [Enterでスキップ] > ").strip()
            end_str = input("終了年月 (例: 2023年12月) [Enterでスキップ] > ").strip()
            if start_str:
                try:
                    d_start = datetime.strptime(start_str, "%Y年%m月")
                    filtered_df = filtered_df[filtered_df[0] >= d_start]
                except:
                    print("開始年月の形式が正しくありません")
            if end_str:
                try:
                    year, month = int(end_str.split('年')[0]), int(end_str.split('年')[1].replace('月',''))
                    d_end = datetime(year + 1, 1, 1) if month == 12 else datetime(year, month + 1, 1)
                    filtered_df = filtered_df[filtered_df[0] < d_end]
                except:
                    print("終了年月の形式が正しくありません")
        elif mode == "2":
            print("\n--- 毎年特定月指定 ---")
            months_str = input("抽出したい月をカンマ区切りで入力 (例: 12, 1) > ").strip()
            if months_str:
                try:
                    target_months = [int(m.strip()) for m in months_str.replace('月','').split(',')]
                    filtered_df = filtered_df[filtered_df[0].dt.month.isin(target_months)]
                except:
                    print("月の指定形式が正しくありません。")

        # ---------------------------------------------------------
        # 修正箇所: AND / OR 検索の選択機能を追加
        # ---------------------------------------------------------
        print("\n--- その他の条件 ---")
        keywords_str = input("キーワード指定 (カンマ区切りで複数指定可、例: 楽しい,最高) [Enterでなし] > ").strip()
        keywords = [k.strip() for k in keywords_str.split(',') if k.strip() and k.strip() != "指定なし"]
        
        # 複数キーワードが指定された場合のみ AND / OR を尋ねる
        search_mode = "AND"
        if len(keywords) > 1:
            while True:
                mode_input = input("複数キーワードの検索条件を指定してください (1: すべて含む[AND],  2: いずれかを含む[OR]) [Enterで1] > ").strip()
                if mode_input in ["", "1", "AND", "and", "And"]:
                    search_mode = "AND"
                    break
                elif mode_input in ["2", "OR", "or", "Or"]:
                    search_mode = "OR"
                    break
                else:
                    print("1 または 2 を入力してください。")
        
        like_condition = input("高評価数 (例: 10以上) > ").strip() or "指定なし"
        reply_condition = input("返信数 (例: 1以上) > ").strip() or "指定なし"

        if keywords:
            target_col = filtered_df[1].fillna("").astype(str)
            conds = [target_col.str.contains(k, case=False, na=False) for k in keywords]
            
            final_cond = conds[0]
            for c in conds[1:]:
                if search_mode == "AND":
                    final_cond = final_cond & c
                else:
                    final_cond = final_cond | c
                    
            filtered_df = filtered_df[final_cond]
        # ---------------------------------------------------------

        if like_condition != "指定なし":
            filtered_df = filtered_df[filtered_df[2].apply(lambda x: parse_numeric_condition(like_condition, x))]
        if reply_condition != "指定なし":
            filtered_df = filtered_df[filtered_df[3].apply(lambda x: parse_numeric_condition(reply_condition, x))]

        print(f"\n{g_name} の分析対象データ件数: {len(filtered_df)}件")
        
        if len(filtered_df) > 0:
            default_filename = f"{g_name}_条件抽出後データ.xlsx"
            print(f"💡 {default_filename} の保存先フォルダを選択してください（キャンセルで保存スキップ可能）")
            
            root = tk.Tk()
            root.withdraw()
            root.attributes('-topmost', True)
            save_path = filedialog.asksaveasfilename(
                title=f"{g_name} の抽出後データをエクセルとして保存",
                defaultextension=".xlsx",
                initialfile=default_filename,
                filetypes=[("Excel files", "*.xlsx")]
            )
            
            if save_path:
                try:
                    filtered_df.to_excel(save_path, index=False, header=False)
                    print(f" [成功] 抽出後のエクセルファイルを保存しました: {save_path}")
                except Exception as e:
                    print(f" [警告] 保存に失敗しました: {e} (openpyxlがインストールされているか確認してください)")
            else:
                print(" [スキップ] エクセルファイルの保存をキャンセルしました。")
        else:
            print(" [通知] 条件に合致するデータが0件のため、エクセル保存はスキップします。")

        datasets.append({'name': g_name, 'full': full_data, 'filtered': filtered_df})

    if not datasets or sum(len(d['filtered']) for d in datasets) == 0:
        print("有効な分析対象データがありません。")
        return

    create_cooccurrence_network(datasets, "network_graph_integrated.html")
    print("\nエンターキーを押して終了してください...")
    input()

if __name__ == "__main__":
    main()