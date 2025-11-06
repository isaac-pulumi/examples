"""
Three-Tier Web Application Infrastructure on AWS

This Pulumi program creates a complete three-tier web application infrastructure:
- Web Tier: Application Load Balancer in public subnets
- Application Tier: EC2 instances in private subnets
- Data Tier: RDS database in private subnets

The infrastructure includes:
- VPC with public and private subnets across 2 Availability Zones
- Internet Gateway for public subnet internet access
- NAT Gateway for private subnet outbound internet access (for software patches)
- Security groups with least-privilege access
- Application Load Balancer for web traffic distribution
- EC2 instances (t3.micro) for application processing
- RDS MySQL database (db.t3.micro) for data storage
"""

import pulumi
import pulumi_aws as aws

# Configuration
config = pulumi.Config()
aws_config = pulumi.Config("aws")

# Get the AWS region (default to us-east-1 if not set)
region = aws_config.get("region") or "us-east-1"

# Define availability zones
availability_zones = [f"{region}a", f"{region}b"]

# VPC CIDR block
vpc_cidr = "10.0.0.0/16"

# Create VPC
vpc = aws.ec2.Vpc(
    "three-tier-vpc",
    cidr_block=vpc_cidr,
    enable_dns_hostnames=True,
    enable_dns_support=True,
    tags={
        "Name": "three-tier-vpc",
        "Environment": "production",
    },
)

# Create public subnets (one per AZ)
public_subnets = []
for i, az in enumerate(availability_zones):
    subnet = aws.ec2.Subnet(
        f"public-subnet-{i+1}",
        vpc_id=vpc.id,
        cidr_block=f"10.0.{i}.0/24",
        availability_zone=az,
        map_public_ip_on_launch=True,
        tags={
            "Name": f"public-subnet-{i+1}",
            "Tier": "public",
            "AZ": az,
        },
    )
    public_subnets.append(subnet)

# Create private subnets for application tier (one per AZ)
app_subnets = []
for i, az in enumerate(availability_zones):
    subnet = aws.ec2.Subnet(
        f"app-subnet-{i+1}",
        vpc_id=vpc.id,
        cidr_block=f"10.0.{10+i}.0/24",
        availability_zone=az,
        tags={
            "Name": f"app-subnet-{i+1}",
            "Tier": "application",
            "AZ": az,
        },
    )
    app_subnets.append(subnet)

# Create private subnets for database tier (one per AZ)
db_subnets = []
for i, az in enumerate(availability_zones):
    subnet = aws.ec2.Subnet(
        f"db-subnet-{i+1}",
        vpc_id=vpc.id,
        cidr_block=f"10.0.{20+i}.0/24",
        availability_zone=az,
        tags={
            "Name": f"db-subnet-{i+1}",
            "Tier": "database",
            "AZ": az,
        },
    )
    db_subnets.append(subnet)

# Create Internet Gateway for public subnet internet access
igw = aws.ec2.InternetGateway(
    "internet-gateway",
    vpc_id=vpc.id,
    tags={
        "Name": "three-tier-igw",
    },
)

# Create Elastic IP for NAT Gateway
nat_eip = aws.ec2.Eip(
    "nat-eip",
    domain="vpc",
    tags={
        "Name": "nat-gateway-eip",
    },
)

# Create NAT Gateway in the first public subnet
# NAT Gateway enables private subnet instances to access the internet for software updates
# while preventing inbound connections from the internet
nat_gateway = aws.ec2.NatGateway(
    "nat-gateway",
    allocation_id=nat_eip.id,
    subnet_id=public_subnets[0].id,
    tags={
        "Name": "three-tier-nat-gateway",
    },
)

# Create route table for public subnets
public_route_table = aws.ec2.RouteTable(
    "public-route-table",
    vpc_id=vpc.id,
    tags={
        "Name": "public-route-table",
    },
)

# Create route to Internet Gateway for public subnets
public_route = aws.ec2.Route(
    "public-route",
    route_table_id=public_route_table.id,
    destination_cidr_block="0.0.0.0/0",
    gateway_id=igw.id,
)

# Associate public subnets with public route table
for i, subnet in enumerate(public_subnets):
    aws.ec2.RouteTableAssociation(
        f"public-route-table-association-{i+1}",
        subnet_id=subnet.id,
        route_table_id=public_route_table.id,
    )

# Create route table for private subnets (application tier)
private_route_table = aws.ec2.RouteTable(
    "private-route-table",
    vpc_id=vpc.id,
    tags={
        "Name": "private-route-table",
    },
)

# Create route to NAT Gateway for private subnets
# This allows EC2 instances in private subnets to download software patches
# while remaining inaccessible from the internet
private_route = aws.ec2.Route(
    "private-route",
    route_table_id=private_route_table.id,
    destination_cidr_block="0.0.0.0/0",
    nat_gateway_id=nat_gateway.id,
)

# Associate application subnets with private route table
for i, subnet in enumerate(app_subnets):
    aws.ec2.RouteTableAssociation(
        f"app-route-table-association-{i+1}",
        subnet_id=subnet.id,
        route_table_id=private_route_table.id,
    )

# Associate database subnets with private route table
for i, subnet in enumerate(db_subnets):
    aws.ec2.RouteTableAssociation(
        f"db-route-table-association-{i+1}",
        subnet_id=subnet.id,
        route_table_id=private_route_table.id,
    )

# Security Group for Application Load Balancer (Web Tier)
alb_security_group = aws.ec2.SecurityGroup(
    "alb-security-group",
    vpc_id=vpc.id,
    description="Security group for Application Load Balancer",
    ingress=[
        aws.ec2.SecurityGroupIngressArgs(
            protocol="tcp",
            from_port=80,
            to_port=80,
            cidr_blocks=["0.0.0.0/0"],
            description="Allow HTTP from internet",
        ),
        aws.ec2.SecurityGroupIngressArgs(
            protocol="tcp",
            from_port=443,
            to_port=443,
            cidr_blocks=["0.0.0.0/0"],
            description="Allow HTTPS from internet",
        ),
    ],
    egress=[
        aws.ec2.SecurityGroupEgressArgs(
            protocol="-1",
            from_port=0,
            to_port=0,
            cidr_blocks=["0.0.0.0/0"],
            description="Allow all outbound traffic",
        ),
    ],
    tags={
        "Name": "alb-security-group",
    },
)

# Security Group for EC2 Instances (Application Tier)
app_security_group = aws.ec2.SecurityGroup(
    "app-security-group",
    vpc_id=vpc.id,
    description="Security group for application tier EC2 instances",
    ingress=[
        aws.ec2.SecurityGroupIngressArgs(
            protocol="tcp",
            from_port=80,
            to_port=80,
            security_groups=[alb_security_group.id],
            description="Allow HTTP from ALB",
        ),
    ],
    egress=[
        aws.ec2.SecurityGroupEgressArgs(
            protocol="-1",
            from_port=0,
            to_port=0,
            cidr_blocks=["0.0.0.0/0"],
            description="Allow all outbound traffic (for software updates via NAT Gateway)",
        ),
    ],
    tags={
        "Name": "app-security-group",
    },
)

# Security Group for RDS Database (Data Tier)
db_security_group = aws.ec2.SecurityGroup(
    "db-security-group",
    vpc_id=vpc.id,
    description="Security group for RDS database",
    ingress=[
        aws.ec2.SecurityGroupIngressArgs(
            protocol="tcp",
            from_port=3306,
            to_port=3306,
            security_groups=[app_security_group.id],
            description="Allow MySQL from application tier",
        ),
    ],
    egress=[
        aws.ec2.SecurityGroupEgressArgs(
            protocol="-1",
            from_port=0,
            to_port=0,
            cidr_blocks=["0.0.0.0/0"],
            description="Allow all outbound traffic",
        ),
    ],
    tags={
        "Name": "db-security-group",
    },
)

# Application Load Balancer (Web Tier)
alb = aws.lb.LoadBalancer(
    "app-load-balancer",
    load_balancer_type="application",
    security_groups=[alb_security_group.id],
    subnets=[subnet.id for subnet in public_subnets],
    tags={
        "Name": "three-tier-alb",
    },
)

# Target Group for ALB
target_group = aws.lb.TargetGroup(
    "app-target-group",
    port=80,
    protocol="HTTP",
    vpc_id=vpc.id,
    target_type="instance",
    health_check=aws.lb.TargetGroupHealthCheckArgs(
        enabled=True,
        healthy_threshold=2,
        interval=30,
        matcher="200",
        path="/",
        port="traffic-port",
        protocol="HTTP",
        timeout=5,
        unhealthy_threshold=2,
    ),
    tags={
        "Name": "app-target-group",
    },
)

# ALB Listener
listener = aws.lb.Listener(
    "app-listener",
    load_balancer_arn=alb.arn,
    port=80,
    protocol="HTTP",
    default_actions=[
        aws.lb.ListenerDefaultActionArgs(
            type="forward",
            target_group_arn=target_group.arn,
        )
    ],
)

# Get the latest Amazon Linux 2023 AMI
ami = aws.ec2.get_ami(
    most_recent=True,
    owners=["amazon"],
    filters=[
        aws.ec2.GetAmiFilterArgs(
            name="name",
            values=["al2023-ami-*-x86_64"],
        ),
        aws.ec2.GetAmiFilterArgs(
            name="virtualization-type",
            values=["hvm"],
        ),
    ],
)

# User data script to install a simple web server
user_data = """#!/bin/bash
yum update -y
yum install -y httpd
systemctl start httpd
systemctl enable httpd
echo "<h1>Hello from $(hostname -f)</h1>" > /var/www/html/index.html
"""

# Create EC2 instances in private subnets (Application Tier)
# Using t3.micro (smallest size) as requested
app_instances = []
for i, subnet in enumerate(app_subnets):
    instance = aws.ec2.Instance(
        f"app-instance-{i+1}",
        instance_type="t3.micro",
        ami=ami.id,
        subnet_id=subnet.id,
        vpc_security_group_ids=[app_security_group.id],
        user_data=user_data,
        tags={
            "Name": f"app-instance-{i+1}",
            "Tier": "application",
        },
    )
    app_instances.append(instance)

    # Attach instance to target group
    aws.lb.TargetGroupAttachment(
        f"app-instance-attachment-{i+1}",
        target_group_arn=target_group.arn,
        target_id=instance.id,
        port=80,
    )

# Create DB Subnet Group for RDS
db_subnet_group = aws.rds.SubnetGroup(
    "db-subnet-group",
    subnet_ids=[subnet.id for subnet in db_subnets],
    tags={
        "Name": "three-tier-db-subnet-group",
    },
)

# Create RDS MySQL Database Instance (Data Tier)
# Using db.t3.micro (smallest size) as requested
db_instance = aws.rds.Instance(
    "mysql-database",
    allocated_storage=20,
    engine="mysql",
    engine_version="8.0",
    instance_class="db.t3.micro",
    db_name="appdb",
    username="admin",
    password=config.require_secret("db_password"),
    db_subnet_group_name=db_subnet_group.name,
    vpc_security_group_ids=[db_security_group.id],
    skip_final_snapshot=True,
    publicly_accessible=False,
    multi_az=False,
    tags={
        "Name": "three-tier-mysql-db",
        "Tier": "database",
    },
)

# Export important resource information
pulumi.export("vpc_id", vpc.id)
pulumi.export("vpc_cidr", vpc.cidr_block)
pulumi.export("public_subnet_ids", [subnet.id for subnet in public_subnets])
pulumi.export("app_subnet_ids", [subnet.id for subnet in app_subnets])
pulumi.export("db_subnet_ids", [subnet.id for subnet in db_subnets])
pulumi.export("nat_gateway_id", nat_gateway.id)
pulumi.export("nat_gateway_public_ip", nat_eip.public_ip)
pulumi.export("alb_dns_name", alb.dns_name)
pulumi.export("alb_url", pulumi.Output.concat("http://", alb.dns_name))
pulumi.export("app_instance_ids", [instance.id for instance in app_instances])
pulumi.export("db_endpoint", db_instance.endpoint)
pulumi.export("db_name", db_instance.db_name)
