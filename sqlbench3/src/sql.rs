// Extracted verbatim from zallet-core list_transactions.rs (zallet 7a6ac77).
pub const Q_TXS: &str = r#"SELECT account_uuid,
                mined_height,
                txid,
                expiry_height,
                account_balance_delta,
                fee_paid,
                sent_note_count,
                received_note_count,
                block_time,
                expired_unmined,
                -- Fallback order for transaction history ordering:
                COALESCE(
                    -- Block height the transaction was mined at (if mined and known).
                    mined_height,
                    -- Expiry height for the transaction (if non-zero, which is always the
                    -- case for transactions we create).
                    CASE WHEN expiry_height == 0 THEN NULL ELSE expiry_height END
                    -- Mempool height (i.e. chain height + 1, so it appears most recently
                    -- in history). We represent this with NULL.
                ) AS sort_height
            FROM v_transactions
            WHERE (:account_uuid IS NULL OR account_uuid = :account_uuid)
              AND (
                -- ignore the start height if the provided value is None
                :start_height IS NULL OR
                -- the transaction is mined in the desired range
                mined_height >= :start_height OR
                -- the start height is non-null, but we permit mempool transactions
                (mined_height IS NULL AND :end_height IS NULL)
              )
              AND (
                -- ignore the end height & allow mempool txs if the provided value is None
                :end_height IS NULL OR 
                -- if an end height is provided, then the tx is required to be mined
                mined_height < :end_height
              )
            ORDER BY sort_height ASC NULLS LAST
            LIMIT :limit
            OFFSET :offset"#;
pub const Q_OUT: &str = r#"SELECT
                output_pool,
                output_index,
                from_account_uuid,
                to_account_uuid,
                to_address,
                value,
                is_change,
                memo
             FROM v_tx_outputs
             WHERE txid = :txid"#;
