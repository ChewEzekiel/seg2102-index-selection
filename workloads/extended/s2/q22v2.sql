select cntrycode, count(*) as numcust, sum(c_acctbal) as totacctbal
from (select substr(c_phone, 1, 2) as cntrycode, c_acctbal
      from customer
      where c_nationkey in (20, 7, 15, 0, 12, 5, 11)
        and c_acctbal > (select avg(c_acctbal) from customer
                         where c_acctbal > 0.00 and c_nationkey in (20, 7, 15, 0, 12, 5, 11))
        and not exists (select 1 from orders where o_custkey = c_custkey)) as custsale
group by cntrycode
order by cntrycode;
