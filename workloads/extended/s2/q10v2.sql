select c_custkey, c_name, sum(l_extendedprice * (1 - l_discount)) as revenue,
       c_acctbal, c_address, c_phone, c_comment
from customer, orders, lineitem
where c_custkey = o_custkey and l_orderkey = o_orderkey
  and l_receiptdate >= date '1993-10-01' and l_receiptdate < date '1994-01-01'
  and l_returnflag = 'R'
group by c_custkey, c_name, c_acctbal, c_phone, c_address, c_comment
order by revenue desc
limit 20;
