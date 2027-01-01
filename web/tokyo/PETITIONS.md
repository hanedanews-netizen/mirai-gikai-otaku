# 請願DB 第1期
管理元 https://seigandb.github.io/ 。phase_sync.py と phase.py の分類を統合。常駐実行なし。
web/tokyo で python petitions.py 前回のpetitions.json を実行後にビルドし python check_petitions.py を実行する。初回は存在しないパスを指定。生成物は gikai/petitions.json。前回公開投影と索引により差分を処理し、取得障害時は検証済み前回版を維持。個別IDのURLをキーにする。生データとZIPは配信しない。
全国と各自治体の #petitions で確認。議案検索のテーマを引き継ぐ。分類・自動説明は件名から作成し実現や実施を推定しない。個人情報の疑いがある件名はDBに誘導。外部資料は管理元のURLでありリンク先の可用性は保証しない。
復旧時は配信側の既存手順で該当公開コミットを戻し、ワークフロー変更を戻す場合は並行変更を残す。導入前SOURCE c1a73a06dd90a1f8813aabe241b3d23877b73283。
