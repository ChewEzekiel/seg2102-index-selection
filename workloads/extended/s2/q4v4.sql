select o_orderpriority, count(*) as order_count
from orders
where exists (select 1 from lineitem
              where l_orderkey = o_orderkey and l_commitdate < l_receiptdate
                and l_receiptdate >= date '1993-07-01' and l_receiptdate < date '1993-10-01')
group by o_orderpriority
order by o_orderpriority;
