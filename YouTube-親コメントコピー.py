import pandas as pd
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError
import time
import sys
import re
from datetime import datetime

# 注意: このプログラムを実行するには、pandasに加えてopenpyxlが必要です。
# まだインストールしていない場合は、コマンドプロンプトで以下のコマンドを実行してください。
# pip install openpyxl

# --- ▼▼▼ ここにあなたの情報を入力してください ▼▼▼ ---

# 1. Google Cloud Platformで取得したAPIキー
API_KEY = 'ここに取得APIを書き込む'

# 2. コメントを取得したいYouTube動画のID
VIDEO_ID = 'C65eGLhmLyw'

# 3. 取得したいコメント数の上限（全件取得する場合は None と入力）
MAX_FETCH_COMMENTS = None

# --- ▲▲▲ 設定はここまで ▲▲▲ ---


def sanitize_filename(filename):
    """ファイル名として使用できない文字をアンダースコアに置換します。"""
    return re.sub(r'[\\|/|:|*|?|"|<|>|\|]', '_', filename)


def get_video_details(youtube, video_id):
    """動画のタイトル、投稿日時、再生回数、YouTube上の総コメント数を取得します。"""
    try:
        request = youtube.videos().list(
            part='snippet,statistics',
            id=video_id
        )
        response = request.execute()
        if not response['items']:
            print("エラー: 指定されたIDの動画が見つかりませんでした。")
            return None
        
        item = response['items'][0]
        snippet = item['snippet']
        statistics = item['statistics']
        
        published_at_dt = datetime.fromisoformat(snippet['publishedAt'].replace('Z', '+00:00'))
        
        video_details = {
            'title': snippet['title'],
            'published_at': published_at_dt.strftime('%Y年%m月%d日 %H:%M:%S'),
            'view_count': int(statistics.get('viewCount', 0)),
            'youtube_comment_count': int(statistics.get('commentCount', 0)) # YouTube表示上の総コメント数を追加
        }
        return video_details

    except HttpError as e:
        print(f"\n動画情報の取得中にAPIエラーが発生しました: {e}")
        return None
    except Exception as e:
        print(f"\n動画情報の取得中に予期せぬエラーが発生しました: {e}")
        return None


def get_youtube_comments(youtube, video_id, max_comments=None):
    """指定された動画の全親コメント情報を取得し、子コメントの合計数も算出します。"""
    comments_list = []
    total_reply_count = 0
    next_page_token = None

    print("コメントの取得を開始します...")
    if max_comments:
        print(f"取得上限: {max_comments}件")

    while True:
        if max_comments and len(comments_list) >= max_comments:
            print(f"\n指定された上限 {max_comments} 件に達したため、取得を終了します。")
            break

        try:
            request = youtube.commentThreads().list(
                part='snippet,replies',
                videoId=video_id,
                maxResults=100,
                order='relevance',
                pageToken=next_page_token,
                textFormat='plainText'
            )
            response = request.execute()

        except HttpError as e:
            # (エラーハンドリングは変更なし)
            print(f"\nAPIリクエスト中にエラーが発生しました: {e}")
            return None, 0
        except Exception as e:
            print(f"\n予期せぬエラーが発生しました: {e}")
            return None, 0

        for item in response['items']:
            top_level_comment = item['snippet']['topLevelComment']['snippet']
            reply_count = item['snippet']['totalReplyCount']
            total_reply_count += reply_count
            
            published_at_dt = datetime.fromisoformat(top_level_comment['publishedAt'].replace('Z', '+00:00'))

            comments_list.append({
                '投稿日時': published_at_dt.strftime('%Y-%m-%d %H:%M:%S'),
                'コメント内容': top_level_comment['textDisplay'],
                '高評価数': top_level_comment['likeCount'],
                '返信数': reply_count
            })
            sys.stdout.write(f"\r取得済み親コメント数: {len(comments_list)}")
            sys.stdout.flush()

        next_page_token = response.get('nextPageToken')
        if not next_page_token:
            print("\n全てのコメントページの取得が完了しました。")
            break

        time.sleep(0.1)
    
    parent_comments_count = len(comments_list)
    print(f"\n合計 {parent_comments_count} 件の親コメントを取得しました。")
    return pd.DataFrame(comments_list), total_reply_count


if __name__ == '__main__':
    if 'ここにあなたのAPIキーを入力してください' in API_KEY or 'ここに動画のIDを入力してください' in VIDEO_ID:
        print("エラー: プログラム上部の `API_KEY` と `VIDEO_ID` をご自身の情報に書き換えてください。")
    else:
        execution_time = datetime.now().strftime('%Y-%m-%d %H:%M:%S')

        try:
            youtube = build('youtube', 'v3', developerKey=API_KEY)
        except Exception as e:
            print(f"APIクライアントのビルド中にエラーが発生しました: {e}")
            sys.exit(1)

        # 1. 動画の詳細情報を取得
        video_details = get_video_details(youtube, VIDEO_ID)
        if not video_details:
            print("動画情報が取得できなかったため、処理を終了します。")
            sys.exit(1)
        
        youtube_display_count = video_details.get('youtube_comment_count', 0)

        print("\n--- 動画情報 ---")
        print(f"タイトル: {video_details['title']}")
        print(f"YouTube上の総コメント数: {youtube_display_count:,} 件")

        # 2. コメントを取得
        df_comments, total_reply_count = get_youtube_comments(youtube, VIDEO_ID, max_comments=MAX_FETCH_COMMENTS)

        if df_comments is not None and not df_comments.empty:
            parent_count = len(df_comments)
            total_fetched_comments = parent_count + total_reply_count
            
            print("\n--- APIによるコメント取得結果 ---")
            print(f"取得した親コメント数: {parent_count:,} 件")
            print(f"取得した子コメント合計数: {total_reply_count:,} 件")
            print(f"取得コメント合計: {total_fetched_comments:,} 件")

            # --- データを単一のExcelシートにまとめる ---

            # 3. 概要情報用のデータフレームを横一行で作成
            summary_data = {
                '集計日時': [execution_time],
                '動画タイトル': [video_details['title']],
                '動画ID': [VIDEO_ID],
                '動画投稿日時': [video_details['published_at']],
                '再生回数 (取得時)': [video_details['view_count']],
                'YouTube表示上の総コメント数': [youtube_display_count],
                '取得した親コメント数': [parent_count],
                '取得した子コメント合計数': [total_reply_count],
                '取得コメント合計 (親+子)': [total_fetched_comments]
            }
            df_summary = pd.DataFrame(summary_data)
            
            # 列の順序を整理
            df_summary = df_summary[[
                '集計日時', '動画タイトル', '動画ID', '動画投稿日時', '再生回数 (取得時)',
                'YouTube表示上の総コメント数', '取得した親コメント数',
                '取得した子コメント合計数', '取得コメント合計 (親+子)'
            ]]

            # 4. コメント一覧用のデータフレームを準備
            df_comments_sorted = df_comments.sort_values(by='高評価数', ascending=False, ignore_index=True)
            df_comments_sorted = df_comments_sorted[['投稿日時', 'コメント内容', '高評価数', '返信数']]

            # 5. Excelファイルとして同一シートに書き出す
            sanitized_title = sanitize_filename(video_details['title'])
            output_filename = f'{sanitized_title}_analysis.xlsx'

            try:
                with pd.ExcelWriter(output_filename, engine='openpyxl') as writer:
                    df_summary.to_excel(writer, sheet_name='YouTube分析結果', index=False)
                    
                    start_row = 3
                    df_comments_sorted.to_excel(writer, sheet_name='YouTube分析結果', index=False, startrow=start_row)
                
                print(f"\n✅ 全ての情報を '{output_filename}' の単一シートに保存しました。")

            except Exception as e:
                print(f"\nExcelファイルの保存中にエラーが発生しました: {e}")
                print("ヒント: pip install openpyxl を実行して、必要なライブラリがインストールされているか確認してください。")

        elif df_comments is not None:
            print("\nコメントが見つかりませんでした。")