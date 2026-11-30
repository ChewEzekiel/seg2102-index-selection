select o_orderpriority, count(*) as order_count
from orders
where o_clerk = 'Clerk#000000042'
  and exists (select 1 from lineitem where l_orderkey = o_orderkey and l_commitdate < l_receiptdate)
group by o_orderpriority
order by o_orderpriority;
